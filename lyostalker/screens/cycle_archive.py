"""Cycle archive, styled consistently with the audit trail."""

import json
import tkinter as tk
from tkinter import ttk
from datetime import datetime
import customtkinter as ctk

from lyostalker.ui_theme import COLOR, ELEMENT, FONT_FAMILY, FONT_SIZE


def display_time(value):
    if not value:
        return "—"
    try:
        return datetime.fromisoformat(value).strftime("%d.%m.%Y %H:%M:%S")
    except ValueError:
        return value


class CycleArchiveScreen(ctk.CTkFrame):
    def __init__(self, parent, store, on_back, on_export, on_report):
        super().__init__(parent, fg_color=COLOR["background"], corner_radius=0)
        self.store = store
        self.on_export = on_export
        self.on_report = on_report
        self.selected_id = None
        self.sort_reverse = True
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=40, pady=(20, 10))
        ctk.CTkLabel(header, text="АРХІВ ЦИКЛІВ", text_color=COLOR["text"],
                     font=(FONT_FAMILY, FONT_SIZE["menu_title"], "bold")).pack(anchor="w")
        ctk.CTkLabel(header, text="Перегляд збережених циклів та повторний експорт",
                     text_color=COLOR["muted"], font=(FONT_FAMILY, FONT_SIZE["description"])).pack(anchor="w")
        card = ctk.CTkFrame(self, fg_color=COLOR["surface"], corner_radius=ELEMENT["corner_radius"],
                            border_width=1, border_color=COLOR["border"])
        card.pack(fill="both", expand=True, padx=40, pady=(0, 12))
        table_frame = ttk.Frame(card)
        table_frame.pack(fill="both", expand=True, padx=12, pady=12)
        columns = ("id", "start", "end", "status", "product", "series", "sensors")
        self.table = ttk.Treeview(table_frame, columns=columns, show="headings", selectmode="browse",
                                  style="Archive.Treeview", height=10)
        style = ttk.Style(self)
        style.configure("Archive.Treeview", font=(FONT_FAMILY, 10), rowheight=32,
                        background=COLOR["surface"], fieldbackground=COLOR["surface"], foreground=COLOR["text"])
        style.configure("Archive.Treeview.Heading", font=(FONT_FAMILY, 10, "bold"),
                        background=COLOR["icon_background"], foreground=COLOR["primary"], padding=7)
        for key, title, width in zip(columns, ("ID циклу", "Початок", "Завершення", "Статус", "Препарат", "Серії", "Датчики T / P"),
                                     (125, 155, 155, 100, 145, 125, 105)):
            self.table.heading(key, text=title, command=self.sort if key == "start" else "")
            self.table.column(key, width=width, minwidth=75, anchor="w")
        y = ttk.Scrollbar(table_frame, orient="vertical", command=self.table.yview)
        x = ttk.Scrollbar(table_frame, orient="horizontal", command=self.table.xview)
        self.table.configure(yscrollcommand=y.set, xscrollcommand=x.set)
        x.pack(side="bottom", fill="x")
        y.pack(side="right", fill="y")
        self.table.pack(fill="both", expand=True)
        self.table.tag_configure("odd", background=COLOR["icon_background"])
        self.table.bind("<<TreeviewSelect>>", self.select)
        self.details = ctk.CTkLabel(card, text="Оберіть цикл для перегляду відомостей.",
                                   text_color=COLOR["muted"], anchor="w", justify="left",
                                   font=(FONT_FAMILY, FONT_SIZE["description"]))
        self.details.pack(fill="x", padx=18, pady=(0, 14))
        footer = ctk.CTkFrame(self, fg_color="transparent")
        footer.pack(fill="x", padx=40, pady=(0, 16))
        self.buttons = []
        for title, action in (("←  НАЗАД", on_back), ("Експорт CSV", lambda: self.export("csv")),
                              ("Сформувати звіт", self.report)):
            button = ctk.CTkButton(footer, text=title, command=action, height=ELEMENT["field_height"],
                                   fg_color=COLOR["primary"], hover_color=COLOR["primary_hover"],
                                   font=(FONT_FAMILY, FONT_SIZE["button"], "bold"))
            button.pack(side="left" if title.startswith("←") else "right", padx=4)
            if not title.startswith("←"):
                self.buttons.append(button)

    def refresh(self):
        self.selected_id = None
        self.table.delete(*self.table.get_children())
        for i, (cid, start, end, status, raw) in enumerate(sorted(self.store.list_cycles(), key=lambda r: r[1], reverse=self.sort_reverse)):
            data = json.loads(raw)
            meta = data.get("metadata", {})
            series = ", ".join(str(s.get("batch", "")) for s in data.get("series", [])) or meta.get("batch") or "—"
            self.table.insert("", "end", iid=cid, values=(cid, display_time(start), display_time(end),
                "Завершено" if status == "completed" else "Активний", meta.get("product", ""), series,
                f"{len(data.get('registrars', []))} / {len(data.get('pressure_sensors', []))}"),
                tags=("odd",) if i % 2 else ())
        self.details.configure(text="Оберіть цикл для перегляду відомостей.")
        for button in self.buttons:
            button.configure(state="disabled")

    def sort(self):
        self.sort_reverse = not self.sort_reverse
        self.refresh()

    def select(self, _event=None):
        selected = self.table.selection()
        if not selected:
            return
        self.selected_id = selected[0]
        data = self.store.details(self.selected_id)
        sensors = []
        for r in data.get("registrars", []):
            serial = r.get("device_id") or r.get("label") or "—"
            sensors.append(f"{serial} · полиця {r.get('shelf') or '—'} · {'В препараті' if r.get('in_product') else 'На полиці'}")
        pressures = [str(s["serial_number"]) for s in data.get("pressure_sensors", [])]
        self.details.configure(text="Датчики температури: " + ("; ".join(sensors) or "—") +
                               "\nДатчики тиску: " + (", ".join(pressures) or "—"))
        for button in self.buttons:
            button.configure(state="normal")

    def export(self, kind):
        if self.selected_id:
            self.on_export(self.selected_id, kind)

    def report(self):
        if self.selected_id:
            self.on_report(self.selected_id)
