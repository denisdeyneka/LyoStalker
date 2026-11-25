"""Read-only, filterable view of the append-only audit journal."""

import customtkinter as ctk
import json
import tkinter as tk
from tkinter import ttk
from collections.abc import Callable
from typing import Any

from lyostalker.ui_theme import COLOR, ELEMENT, FONT_FAMILY, FONT_SIZE


PAGE_SIZE = 100


class AuditEventDetails(ctk.CTkToplevel):
    def __init__(self, parent: tk.Misc, event: dict[str, Any]) -> None:
        super().__init__(parent)
        self.title("Деталі аудиторської події")
        self.geometry("760x640")
        self.minsize(600, 420)
        self.configure(fg_color=COLOR["background"])
        self.transient(parent.winfo_toplevel())
        frame = ctk.CTkScrollableFrame(self, fg_color=COLOR["surface"], corner_radius=ELEMENT["corner_radius"])
        frame.pack(fill="both", expand=True, padx=20, pady=20)
        ctk.CTkLabel(frame, text="ДЕТАЛІ ПОДІЇ", text_color=COLOR["text"], font=(FONT_FAMILY, FONT_SIZE["section"], "bold"), anchor="w").pack(fill="x", padx=18, pady=(16, 10))
        fields = (
            ("Порядковий номер", event.get("seq")),
            ("ID події", event.get("event_id")),
            ("Дата і час (локальний)", AuditTrailScreen._local_time(event.get("timestamp_utc", ""))),
            ("Дата і час UTC", event.get("timestamp_utc")),
            ("Користувач", event.get("user_name")),
            ("ID користувача", event.get("user_id") or "—"),
            ("Роль", event.get("user_role")),
            ("Категорія", event.get("category")),
            ("Тип події", event.get("event_type")),
            ("Опис", event.get("description")),
            ("Об’єкт", f"{event.get('object_type') or '—'} · {event.get('object_id') or '—'}"),
            ("Результат", event.get("outcome")),
            ("Додаткові відомості", json.dumps(event.get("details", {}), ensure_ascii=False, indent=2)),
            ("Попередній хеш", event.get("previous_hash")),
            ("Хеш події", event.get("event_hash")),
        )
        for label, value in fields:
            row = ctk.CTkFrame(frame, fg_color="transparent")
            row.pack(fill="x", padx=18, pady=5)
            ctk.CTkLabel(row, text=label, width=170, text_color=COLOR["muted"], font=(FONT_FAMILY, FONT_SIZE["description"], "bold"), anchor="nw").pack(side="left", anchor="nw")
            ctk.CTkLabel(row, text="" if value is None else str(value), text_color=COLOR["text"], font=(FONT_FAMILY, FONT_SIZE["description"]), anchor="nw", justify="left", wraplength=490).pack(side="left", fill="x", expand=True, anchor="nw")


class AuditTrailScreen(ctk.CTkFrame):
    def __init__(
        self,
        parent: tk.Misc,
        on_back: Callable[[], None],
        on_load: Callable[[dict[str, str], int], None],
        on_export: Callable[[str, dict[str, str]], None],
    ) -> None:
        super().__init__(parent, fg_color=COLOR["background"], corner_radius=0)
        self._on_load, self._on_export = on_load, on_export
        self._user_ids: dict[str, str] = {}
        self._category_values: dict[str, str] = {"Усі категорії": ""}
        self._outcome_values: dict[str, str] = {"Усі результати": ""}
        self.offset = 0
        self._total = 0
        self.filters: dict[str, str] = {}
        self.events_by_item: dict[str, dict[str, Any]] = {}

        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=ELEMENT["menu_outer_padding"], pady=(20, 8))
        ctk.CTkLabel(header, text="АУДИТОРСЬКИЙ СЛІД", text_color=COLOR["text"], font=(FONT_FAMILY, FONT_SIZE["menu_title"], "bold"), anchor="w").pack(anchor="w")
        self.integrity_label = ctk.CTkLabel(header, text="Цілісність: перевіряється", text_color=COLOR["muted"], font=(FONT_FAMILY, FONT_SIZE["description"], "bold"), anchor="w")
        self.integrity_label.pack(anchor="w", pady=(4, 0))

        filters = ctk.CTkFrame(self, fg_color=COLOR["surface"], corner_radius=ELEMENT["corner_radius"], border_width=1, border_color=COLOR["border"])
        filters.pack(fill="x", padx=ELEMENT["menu_outer_padding"], pady=(0, 10))
        for col in range(6):
            filters.grid_columnconfigure(col, weight=1 if col in (0, 1, 2) else 0)
        self.start_date = self._entry(filters, "Від YYYY-MM-DD", 0, 0)
        self.end_date = self._entry(filters, "До YYYY-MM-DD", 0, 1)
        self.user_filter = self._combo(filters, ["Усі користувачі"], 0, 2)
        self.category_filter = self._combo(filters, list(self._category_values), 0, 3)
        self.outcome_filter = self._combo(filters, list(self._outcome_values), 0, 4)
        self.search_text = self._entry(filters, "Пошук за описом", 1, 0)
        self.cycle_search = self._entry(filters, "ID циклу", 1, 1)
        self.series_search = self._entry(filters, "Номер серії", 1, 2)
        ctk.CTkButton(filters, text="ЗНАЙТИ", command=self.apply_filters, height=38, corner_radius=ELEMENT["field_radius"], fg_color=COLOR["primary"], hover_color=COLOR["primary_hover"], text_color=COLOR["surface"], font=(FONT_FAMILY, FONT_SIZE["description"], "bold")).grid(row=1, column=3, sticky="ew", padx=5, pady=(4, 12))
        ctk.CTkButton(filters, text="СКИНУТИ", command=self.reset_filters, height=38, corner_radius=ELEMENT["field_radius"], fg_color=COLOR["surface"], hover_color=COLOR["menu_hover"], text_color=COLOR["primary"], border_width=1, border_color=COLOR["border"], font=(FONT_FAMILY, FONT_SIZE["description"], "bold")).grid(row=1, column=4, sticky="ew", padx=5, pady=(4, 12))

        table_frame = ctk.CTkFrame(self, fg_color=COLOR["surface"], corner_radius=ELEMENT["corner_radius"], border_width=1, border_color=COLOR["border"])
        table_frame.pack(fill="both", expand=True, padx=ELEMENT["menu_outer_padding"], pady=(0, 8))
        columns = ("time", "user", "role", "category", "description", "object", "outcome")
        self.table = ttk.Treeview(table_frame, columns=columns, show="headings", height=14)
        headings = {"time": "Дата і час", "user": "Користувач", "role": "Роль", "category": "Категорія", "description": "Дія", "object": "Об’єкт", "outcome": "Результат"}
        widths = {"time": 155, "user": 150, "role": 78, "category": 105, "description": 310, "object": 150, "outcome": 95}
        for column in columns:
            self.table.heading(column, text=headings[column])
            self.table.column(column, width=widths[column], minwidth=70, stretch=column in {"description", "object"}, anchor="w")
        scrollbar = ttk.Scrollbar(table_frame, orient="vertical", command=self.table.yview)
        horizontal = ttk.Scrollbar(table_frame, orient="horizontal", command=self.table.xview)
        self.table.configure(yscrollcommand=scrollbar.set, xscrollcommand=horizontal.set)
        horizontal.pack(side="bottom", fill="x", padx=10, pady=(0, 8))
        self.table.pack(side="left", fill="both", expand=True, padx=(10, 0), pady=10)
        scrollbar.pack(side="right", fill="y", padx=(0, 8), pady=10)
        self.table.bind("<Double-1>", self._open_selected)
        self.table.bind("<Return>", self._open_selected)

        footer = ctk.CTkFrame(self, fg_color="transparent")
        footer.pack(fill="x", padx=ELEMENT["menu_outer_padding"], pady=(0, 14))
        ctk.CTkButton(footer, text="←  НАЗАД", command=on_back, width=140, height=ELEMENT["field_height"], corner_radius=ELEMENT["field_radius"], fg_color=COLOR["surface"], hover_color=COLOR["menu_hover"], text_color=COLOR["primary"], border_width=1, border_color=COLOR["border"], font=(FONT_FAMILY, FONT_SIZE["button"], "bold")).pack(side="left")
        self.page_label = ctk.CTkLabel(footer, text="0 подій", text_color=COLOR["muted"], font=(FONT_FAMILY, FONT_SIZE["description"]))
        self.page_label.pack(side="left", padx=20)
        self.previous_button = ctk.CTkButton(footer, text="←", command=self.previous_page, width=42, height=38, corner_radius=ELEMENT["field_radius"], fg_color=COLOR["surface"], hover_color=COLOR["menu_hover"], text_color=COLOR["primary"], border_width=1, border_color=COLOR["border"])
        self.previous_button.pack(side="left", padx=3)
        self.next_button = ctk.CTkButton(footer, text="→", command=self.next_page, width=42, height=38, corner_radius=ELEMENT["field_radius"], fg_color=COLOR["surface"], hover_color=COLOR["menu_hover"], text_color=COLOR["primary"], border_width=1, border_color=COLOR["border"])
        self.next_button.pack(side="left", padx=3)
        self.csv_button = ctk.CTkButton(footer, text="CSV", command=lambda: self._on_export("csv", self.filters), width=72, height=38, corner_radius=ELEMENT["field_radius"], fg_color=COLOR["primary"], hover_color=COLOR["primary_hover"], text_color=COLOR["surface"])
        self.csv_button.pack(side="right", padx=(8, 0))
        self.pdf_button = ctk.CTkButton(footer, text="PDF", command=lambda: self._on_export("pdf", self.filters), width=72, height=38, corner_radius=ELEMENT["field_radius"], fg_color=COLOR["primary"], hover_color=COLOR["primary_hover"], text_color=COLOR["surface"])
        self.pdf_button.pack(side="right")

    def _entry(self, parent: ctk.CTkFrame, placeholder: str, row: int, col: int, *, columnspan: int = 1) -> ctk.CTkEntry:
        entry = ctk.CTkEntry(parent, placeholder_text=placeholder, height=38, corner_radius=ELEMENT["field_radius"], border_color=COLOR["border"], fg_color=COLOR["surface"], font=(FONT_FAMILY, FONT_SIZE["description"]))
        entry.grid(row=row, column=col, columnspan=columnspan, sticky="ew", padx=5, pady=(10 if row == 0 else 4, 4))
        return entry

    def _combo(self, parent: ctk.CTkFrame, values: list[str], row: int, col: int) -> ctk.CTkComboBox:
        combo = ctk.CTkComboBox(parent, values=values, state="readonly", height=38, corner_radius=ELEMENT["field_radius"], border_color=COLOR["border"], fg_color=COLOR["surface"], font=(FONT_FAMILY, FONT_SIZE["description"]), dropdown_font=(FONT_FAMILY, FONT_SIZE["description"]), button_color=COLOR["primary"], button_hover_color=COLOR["surface"])
        combo.set(values[0] if values else "")
        combo.grid(row=row, column=col, sticky="ew", padx=5, pady=(10 if row == 0 else 4, 4))
        return combo

    def set_filter_options(self, options: dict[str, list[Any]], accounts: list[Any]) -> None:
        account_by_id = {account.user_id: account for account in accounts}
        user_labels = ["Усі користувачі"]
        self._user_ids = {user_labels[0]: ""}
        user_labels.append("SYSTEM")
        self._user_ids["SYSTEM"] = "__SYSTEM__"
        for user_id in options.get("users", []):
            account = account_by_id.get(user_id)
            label = account.display_name if account else user_id
            if label in self._user_ids:
                label = f"{label} · {user_id[:6]}"
            user_labels.append(label)
            self._user_ids[label] = user_id
        self.user_filter.configure(values=user_labels)
        self.user_filter.set(user_labels[0])
        self._category_values = {"Усі категорії": ""}
        self._category_values.update({value: value for value in options.get("categories", [])})
        self.category_filter.configure(values=list(self._category_values))
        self.category_filter.set("Усі категорії")
        self._outcome_values = {"Усі результати": ""}
        self._outcome_values.update({value: value for value in options.get("outcomes", [])})
        self.outcome_filter.configure(values=list(self._outcome_values))
        self.outcome_filter.set("Усі результати")

    def collect_filters(self) -> dict[str, str]:
        user_label = self.user_filter.get()
        return {
            "start_date": self.start_date.get().strip(),
            "end_date": self.end_date.get().strip(),
            "user_id": self._user_ids.get(user_label, ""),
            "category": self._category_values.get(self.category_filter.get(), ""),
            "outcome": self._outcome_values.get(self.outcome_filter.get(), ""),
            "query": self.search_text.get().strip(),
            "cycle_id": self.cycle_search.get().strip(),
            "series": self.series_search.get().strip(),
        }

    def apply_filters(self) -> None:
        self.filters = self.collect_filters()
        self.offset = 0
        self._on_load(self.filters, self.offset)

    def reset_filters(self) -> None:
        for entry in (self.start_date, self.end_date, self.search_text, self.cycle_search, self.series_search):
            entry.delete(0, "end")
        self.user_filter.set("Усі користувачі")
        self.category_filter.set("Усі категорії")
        self.outcome_filter.set("Усі результати")
        self.apply_filters()

    def next_page(self) -> None:
        if self.offset + PAGE_SIZE < self._total:
            self.offset += PAGE_SIZE
            self._on_load(self.filters, self.offset)

    def previous_page(self) -> None:
        if self.offset:
            self.offset = max(0, self.offset - PAGE_SIZE)
            self._on_load(self.filters, self.offset)

    def show_events(self, events: list[dict[str, Any]], total: int, integrity_ok: bool, integrity_message: str) -> None:
        self._total = total
        self.events_by_item.clear()
        for item in self.table.get_children():
            self.table.delete(item)
        for event in events:
            obj = "—"
            if event.get("object_type") or event.get("object_id"):
                obj = f"{event.get('object_type') or ''} {event.get('object_id') or ''}".strip()
            item = self.table.insert("", "end", values=(
                self._local_time(event.get("timestamp_utc", "")), event.get("user_name", ""), event.get("user_role", ""),
                event.get("category", ""), event.get("description", ""), obj, event.get("outcome", ""),
            ))
            self.events_by_item[item] = event
        color = COLOR["primary"] if integrity_ok else COLOR["error"]
        prefix = "Цілісність підтверджена" if integrity_ok else "ПОРУШЕННЯ ЦІЛІСНОСТІ"
        self.integrity_label.configure(text=f"{prefix} · {integrity_message}", text_color=color)
        export_state = "normal" if integrity_ok else "disabled"
        self.csv_button.configure(state=export_state)
        self.pdf_button.configure(state=export_state)
        first = 0 if total == 0 else self.offset + 1
        last = min(self.offset + len(events), total)
        self.page_label.configure(text=f"{first}–{last} із {total} подій")
        self.previous_button.configure(state="normal" if self.offset else "disabled")
        self.next_button.configure(state="normal" if self.offset + PAGE_SIZE < total else "disabled")

    @staticmethod
    def _local_time(value: str) -> str:
        try:
            from datetime import datetime
            return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone().strftime("%d.%m.%Y %H:%M:%S")
        except ValueError:
            return value

    def show_error(self, message: str) -> None:
        self.integrity_label.configure(text=message, text_color=COLOR["error"])

    def _open_selected(self, _event: tk.Event | None = None) -> None:
        selected = self.table.selection()
        if selected and selected[0] in self.events_by_item:
            AuditEventDetails(self, self.events_by_item[selected[0]])
