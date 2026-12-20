"""Application settings, edited locally until saved."""

import tkinter as tk
from tkinter import filedialog
import customtkinter as ctk
from serial.tools import list_ports

from lyostalker.ui_theme import COLOR, ELEMENT, FONT_FAMILY, FONT_SIZE
from lyostalker.config import RECORD_INTERVAL_OPTIONS


class SettingsScreen(ctk.CTkFrame):
    def __init__(self, parent, on_back, on_save):
        super().__init__(parent, fg_color=COLOR["background"], corner_radius=0)
        self.path = tk.StringVar(master=self)
        self.port = tk.StringVar(master=self)
        self.interval = tk.StringVar(master=self)
        card = ctk.CTkFrame(self, fg_color=COLOR["surface"], corner_radius=ELEMENT["corner_radius"],
                            border_width=1, border_color=COLOR["border"])
        card.place(relx=0.5, rely=0.52, anchor="center", relwidth=0.8, relheight=0.88)
        content = ctk.CTkScrollableFrame(card, fg_color="transparent")
        content.pack(fill="both", expand=True, padx=24, pady=16)
        content.grid_columnconfigure(0, weight=1)
        def label(text, row, size, color):
            ctk.CTkLabel(content, text=text, text_color=color, anchor="w",
                         font=(FONT_FAMILY, size, "bold" if row == 0 else "normal")).grid(
                             row=row, column=0, sticky="ew", pady=(10, 4))
        label("НАЛАШТУВАННЯ", 0, FONT_SIZE["menu_title"], COLOR["text"])
        label("Місце зберігання бази вимірювань", 1, FONT_SIZE["field"], COLOR["text"])
        row = ctk.CTkFrame(content, fg_color="transparent")
        row.grid(row=2, column=0, sticky="ew")
        row.grid_columnconfigure(0, weight=1)
        ctk.CTkEntry(row, textvariable=self.path, state="readonly", height=ELEMENT["field_height"]).grid(row=0, column=0, sticky="ew")
        ctk.CTkButton(row, text="Обрати…", width=100, height=ELEMENT["field_height"],
                      fg_color=COLOR["primary"], hover_color=COLOR["primary_hover"],
                      command=self.choose).grid(row=0, column=1, padx=(8, 0))
        label("COM-порт приймача ESP32", 3, FONT_SIZE["field"], COLOR["text"])
        self.combo = ctk.CTkComboBox(content, variable=self.port, state="readonly",
            height=ELEMENT["field_height"], fg_color=COLOR["surface"], border_color=COLOR["border"],
            button_color=COLOR["primary"], button_hover_color=COLOR["primary_hover"])
        self.combo.grid(row=4, column=0, sticky="ew")
        self.error = ctk.CTkLabel(content, text="", text_color=COLOR["error"], anchor="w")
        label("Інтервал запису історичних вимірювань", 5, FONT_SIZE["field"], COLOR["text"])
        ctk.CTkComboBox(content, variable=self.interval, values=list(RECORD_INTERVAL_OPTIONS), state="readonly",
            height=ELEMENT["field_height"], fg_color=COLOR["surface"], border_color=COLOR["border"],
            button_color=COLOR["primary"], button_hover_color=COLOR["primary_hover"]).grid(row=6, column=0, sticky="ew")
        self.error.grid(row=7, column=0, sticky="ew")
        self.output_paths = {}
        for index, (key, title) in enumerate((("reports", "Папка звітів"), ("exports", "Папка результатів вимірювань"),
                                               ("backups", "Папка резервних копій")), start=8):
            label(title, index * 2, FONT_SIZE["field"], COLOR["text"])
            var = tk.StringVar(master=self)
            self.output_paths[key] = var
            path_row = ctk.CTkFrame(content, fg_color="transparent")
            path_row.grid(row=index * 2 + 1, column=0, sticky="ew")
            path_row.grid_columnconfigure(0, weight=1)
            ctk.CTkEntry(path_row, textvariable=var, state="readonly").grid(row=0, column=0, sticky="ew")
            ctk.CTkButton(path_row, text="Обрати…", width=100,
                          command=lambda v=var: self.choose_output(v)).grid(row=0, column=1, padx=(8, 0))
        self.diagnostics = ctk.CTkLabel(content, text="", anchor="w", text_color=COLOR["muted"])
        self.diagnostics.grid(row=24, column=0, sticky="ew", pady=6)
        buttons = ctk.CTkFrame(content, fg_color="transparent")
        buttons.grid(row=25, column=0, sticky="ew", pady=(8, 0))
        buttons.grid_columnconfigure((0, 1), weight=1)
        ctk.CTkButton(buttons, text="НАЗАД", command=on_back, fg_color=COLOR["surface"],
            text_color=COLOR["primary"], border_width=1, border_color=COLOR["border"],
            hover_color=COLOR["menu_hover"]).grid(row=0, column=0, sticky="ew", padx=(0, 8))
        ctk.CTkButton(buttons, text="ЗБЕРЕГТИ ЗМІНИ", command=lambda: on_save(self.path.get(), self.port.get(), self.interval.get(), {k: v.get() for k, v in self.output_paths.items()}),
            fg_color=COLOR["primary"], hover_color=COLOR["primary_hover"]).grid(row=0, column=1, sticky="ew", padx=(8, 0))

    def choose(self):
        path = filedialog.askdirectory(parent=self, initialdir=self.path.get())
        if path:
            self.path.set(path)

    def choose_output(self, variable):
        path = filedialog.askdirectory(parent=self, initialdir=variable.get())
        if path:
            variable.set(path)

    def load(self, directory, port, interval, outputs, diagnostics):
        self.path.set(str(directory))
        ports = sorted({p.device for p in list_ports.comports()} | {port})
        self.combo.configure(values=ports)
        self.port.set(port)
        self.interval.set(next(label for label, seconds in RECORD_INTERVAL_OPTIONS.items() if seconds == interval))
        for key, variable in self.output_paths.items():
            variable.set(str(outputs[key]))
        self.diagnostics.configure(text=diagnostics)
        self.error.configure(text="")
