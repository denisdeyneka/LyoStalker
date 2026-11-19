"""Welcome screen."""

import tkinter as tk
from tkinter import ttk


class WelcomeScreen(ttk.Frame):
    def __init__(self, parent: tk.Misc, on_start) -> None:
        super().__init__(parent)
        center = ttk.Frame(self)
        center.place(relx=0.5, rely=0.5, anchor="center")

        ttk.Label(
            center,
            text="ТОВ БІОЛІК ФАРМА",
            font=("Arial", 20, "bold"),
            foreground="#1765B3",
        ).pack(pady=(0, 15))
        ttk.Label(center, text="LyoStalker", font=("Arial", 32, "bold")).pack(pady=5)
        ttk.Label(
            center,
            text="Система моніторингу температури\nпід час ліофілізації",
            font=("Arial", 16),
            justify="center",
        ).pack(pady=(5, 35))
        ttk.Button(
            center,
            text="РОЗПОЧАТИ МОНІТОРИНГ",
            style="Large.TButton",
            command=on_start,
        ).pack(ipadx=30, ipady=10)

