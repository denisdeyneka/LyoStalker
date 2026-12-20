"""Completed-cycle summary and temperature graph window."""

import tkinter as tk
from tkinter import ttk, messagebox


class CompletedCycleScreen(ttk.Frame):
    def __init__(self, parent: tk.Misc, on_report, on_export, on_new_cycle, on_graph) -> None:
        super().__init__(parent)
        self.center = ttk.Frame(self)
        self.center.place(relx=0.5, rely=0.46, anchor="center")
        self.content = ttk.Frame(self.center)
        self.content.pack()

        buttons = ttk.Frame(self)
        buttons.place(relx=0.5, rely=0.88, anchor="center")
        ttk.Button(buttons, text="Сформувати звіт", style="Action.TButton", command=on_report).pack(
            side="left", padx=6
        )
        ttk.Button(buttons, text="Експорт даних датчиків", style="Action.TButton", command=on_export).pack(
            side="left", padx=6
        )
        ttk.Button(buttons, text="Графіки", style="Action.TButton", command=on_graph).pack(
            side="left", padx=6
        )
        ttk.Button(buttons, text="Нове вимірювання", style="Action.TButton", command=on_new_cycle).pack(
            side="left", padx=6
        )

    def show_summary(self, summary: list[tuple[str, str]]) -> None:
        for widget in self.content.winfo_children():
            widget.destroy()
        ttk.Label(
            self.content,
            text="ІНФОРМАЦІЯ ПРО ПРОЦЕС",
            font=("Arial", 21, "bold"),
        ).pack(pady=(0, 16))
        for label, value in summary:
            row = ttk.Frame(self.content)
            row.pack(fill="x", pady=3)
            ttk.Label(row, text=label, width=30, font=("Arial", 11, "bold")).pack(side="left")
            ttk.Label(row, text=value, font=("Arial", 12)).pack(side="left", padx=12)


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

