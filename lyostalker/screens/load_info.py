"""Cycle and product loading information form."""

import tkinter as tk
from tkinter import ttk


class LoadInfoScreen(ttk.Frame):
    def __init__(self, parent: tk.Misc, on_back, on_next) -> None:
        super().__init__(parent)
        self.values = {
            "product": tk.StringVar(),
            "batch": tk.StringVar(),
            "notes": tk.StringVar(),
        }
        self.cycle_id = tk.StringVar()

        center = ttk.Frame(self)
        center.place(relx=0.5, rely=0.5, anchor="center")
        ttk.Label(
            center,
            text="ІНФОРМАЦІЯ ПРО ЗАВАНТАЖЕННЯ",
            font=("Arial", 21, "bold"),
        ).grid(row=0, column=0, columnspan=2, pady=(0, 22))

        fields = [("cycle_id", "ID Циклу"), ("product", "Препарат"), ("batch", "Серія"), ("notes", "Примітки")]
        for row, (key, label) in enumerate(fields, start=1):
            ttk.Label(center, text=label, font=("Arial", 12)).grid(
                row=row, column=0, sticky="w", padx=(0, 18), pady=8
            )
            if key == "cycle_id":
                ttk.Entry(center, textvariable=self.cycle_id, state="readonly", width=34).grid(
                    row=row, column=1, sticky="ew", pady=8
                )
            else:
                ttk.Entry(center, textvariable=self.values[key], width=34).grid(
                    row=row, column=1, sticky="ew", pady=8
                )

        buttons = ttk.Frame(center)
        buttons.grid(row=5, column=0, columnspan=2, sticky="ew", pady=(20, 0))
        ttk.Button(buttons, text="Повернутися", command=on_back).pack(side="left")
        ttk.Button(buttons, text="Далі", style="Action.TButton", command=on_next).pack(side="right")

    def set_cycle_id(self, cycle_id: str) -> None:
        self.cycle_id.set(cycle_id)

    def get_values(self) -> dict[str, str]:
        values = {key: variable.get().strip() for key, variable in self.values.items()}
        values["cycle_id"] = self.cycle_id.get()
        return values

