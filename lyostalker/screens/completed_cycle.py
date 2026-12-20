"""Completed-cycle summary and temperature graph window."""

import tkinter as tk
from tkinter import ttk, messagebox
import customtkinter as ctk

from lyostalker.ui_theme import COLOR, ELEMENT, FONT_FAMILY, FONT_SIZE


class CompletedCycleScreen(ctk.CTkFrame):
    def __init__(self, parent: tk.Misc, on_report, on_export, on_new_cycle, on_graph, on_menu) -> None:
        super().__init__(parent, fg_color=COLOR["background"], corner_radius=0)
        self.card = ctk.CTkFrame(self, fg_color=COLOR["surface"], corner_radius=ELEMENT["corner_radius"],
                                 border_width=1, border_color=COLOR["border"])
        self.card.pack(fill="both", expand=True, padx=40, pady=(28, 12))
        ctk.CTkLabel(self.card, text="ІНФОРМАЦІЯ ПРО ЗАВЕРШЕНИЙ ЦИКЛ",
                     text_color=COLOR["primary"], font=(FONT_FAMILY, FONT_SIZE["load_title"], "bold")
                     ).pack(pady=(20, 12))
        self.content = ctk.CTkScrollableFrame(self.card, fg_color="transparent")
        self.content.pack(fill="both", expand=True, padx=28, pady=(0, 16))
        self.output_status = ctk.CTkLabel(self, text="", text_color=COLOR["primary"],
                                          font=(FONT_FAMILY, FONT_SIZE["description"]), wraplength=1000)
        self.output_status.pack(fill="x", padx=40, pady=(0, 8))
        buttons = ctk.CTkFrame(self, fg_color="transparent")
        buttons.pack(fill="x", padx=40, pady=(0, 24))
        for title, command in (("ГОЛОВНЕ МЕНЮ", on_menu), ("Переглянути звіт", on_report),
                               ("Переглянути дані", on_export), ("Графіки", on_graph),
                               ("Нове вимірювання", on_new_cycle)):
            ctk.CTkButton(buttons, text=title, command=command,
                          fg_color=COLOR["primary"] if title == "ГОЛОВНЕ МЕНЮ" else COLOR["surface"],
                          hover_color=COLOR["primary_hover"] if title == "ГОЛОВНЕ МЕНЮ" else COLOR["menu_hover"],
                          text_color=COLOR["surface"] if title == "ГОЛОВНЕ МЕНЮ" else COLOR["primary"],
                          border_width=1, border_color=COLOR["border"], corner_radius=ELEMENT["field_radius"],
                          height=ELEMENT["field_height"], font=(FONT_FAMILY, FONT_SIZE["button"], "bold")
                          ).pack(side="left", expand=True, fill="x", padx=4)

    def show_summary(self, summary: list[tuple[str, str]]) -> None:
        for widget in self.content.winfo_children():
            widget.destroy()
        self.content.grid_columnconfigure(0, weight=1)
        for index, (label, value) in enumerate(summary):
            row = ctk.CTkFrame(self.content, fg_color=COLOR["icon_background"] if index % 2 else COLOR["surface"],
                               corner_radius=ELEMENT["field_radius"])
            row.grid(row=index, column=0, sticky="ew", pady=1)
            row.grid_columnconfigure(0, minsize=300)
            row.grid_columnconfigure(1, weight=1)
            ctk.CTkLabel(row, text=label, anchor="w", text_color=COLOR["primary"],
                         font=(FONT_FAMILY, FONT_SIZE["field"], "bold")
                         ).grid(row=0, column=0, sticky="ew", padx=16, pady=5)
            ctk.CTkLabel(row, text=value, anchor="w", text_color=COLOR["text"],
                         font=(FONT_FAMILY, FONT_SIZE["field"])
                         ).grid(row=0, column=1, sticky="ew", padx=16, pady=5)

    def set_output_status(self, message: str) -> None:
        self.output_status.configure(text=message)


def show_temperature_graph(parent: tk.Misc, cycle: dict) -> None:
    if not cycle or not cycle["records"]:
        messagebox.showinfo("Графіки", "У цьому циклі немає записів для побудови графіка.")
        return

    window = tk.Toplevel(parent)
    window.title("Графік температур")
    window.geometry("1000x600")
    canvas = tk.Canvas(window, background="white")
    canvas.pack(fill="both", expand=True)

    def draw(_event=None) -> None:
        canvas.delete("all")
        width, height = canvas.winfo_width(), canvas.winfo_height()
        left, top, right, bottom = 70, 45, width - 30, height - 75
        canvas.create_line(left, top, left, bottom, fill="#555")
        canvas.create_line(left, bottom, right, bottom, fill="#555")

        values = [
            value
            for record in cycle["records"]
            for value in record.get("values", {}).values()
            if value is not None
        ]
        if not values:
            return
        low, high = min(values), max(values)
        if high == low:
            high += 1
        canvas.create_text(12, top, text=f"{high:.1f}°C", anchor="w")
        canvas.create_text(12, bottom, text=f"{low:.1f}°C", anchor="w")

        colors = ["#1765b3", "#d1495b", "#2a9d8f", "#e9a820", "#7b2cbf", "#577590"]
        records = cycle["records"]
        for index, registrar in enumerate(cycle["registrars"]):
            points = []
            for x_index, record in enumerate(records):
                value = record.get("values", {}).get(registrar["mac"])
                if value is None:
                    continue
                x = left + (right - left) * x_index / max(1, len(records) - 1)
                y = bottom - (bottom - top) * (value - low) / (high - low)
                points.extend((x, y))
            color = colors[index % len(colors)]
            if len(points) >= 4:
                canvas.create_line(*points, fill=color, width=2)
            canvas.create_text(left + 130 * index, 18, text=registrar["label"], fill=color, anchor="w")

    canvas.bind("<Configure>", draw)

