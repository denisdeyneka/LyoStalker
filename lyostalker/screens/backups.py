"""Backup status and manual database backup."""

import customtkinter as ctk
from lyostalker.ui_theme import COLOR, ELEMENT, FONT_FAMILY, FONT_SIZE


class BackupScreen(ctk.CTkFrame):
    def __init__(self, parent, on_back, on_backup):
        super().__init__(parent, fg_color=COLOR["background"], corner_radius=0)
        ctk.CTkLabel(self, text="РЕЗЕРВНЕ КОПІЮВАННЯ", anchor="w", text_color=COLOR["text"],
                     font=(FONT_FAMILY, FONT_SIZE["menu_title"], "bold")).pack(fill="x", padx=40, pady=(24, 10))
        card = ctk.CTkFrame(self, fg_color=COLOR["surface"], corner_radius=ELEMENT["corner_radius"],
                            border_width=1, border_color=COLOR["border"])
        card.pack(fill="both", expand=True, padx=40, pady=(0, 12))
        ctk.CTkLabel(card, text="Остання резервна копія", anchor="w", text_color=COLOR["primary"],
                     font=(FONT_FAMILY, FONT_SIZE["section"], "bold")).pack(fill="x", padx=24, pady=(20, 12))
        self.fields = {}
        for key, label in (("date", "Дата створення"), ("path", "Розташування"),
                           ("size", "Розмір"), ("status", "Стан файлу")):
            row = ctk.CTkFrame(card, fg_color=COLOR["icon_background"], corner_radius=ELEMENT["field_radius"])
            row.pack(fill="x", padx=24, pady=3)
            ctk.CTkLabel(row, text=label, width=180, anchor="w", text_color=COLOR["primary"],
                         font=(FONT_FAMILY, FONT_SIZE["field"], "bold")).pack(side="left", padx=12, pady=8)
            self.fields[key] = ctk.CTkLabel(row, text="—", anchor="w", text_color=COLOR["text"])
            self.fields[key].pack(side="left", fill="x", expand=True, padx=12)
        self.message = ctk.CTkLabel(card, text="", text_color=COLOR["muted"], anchor="w")
        self.message.pack(fill="x", padx=24, pady=12)
        footer = ctk.CTkFrame(self, fg_color="transparent")
        footer.pack(fill="x", padx=40, pady=(0, 20))
        self.back = ctk.CTkButton(footer, text="←  НАЗАД", command=on_back, fg_color=COLOR["surface"],
                                  text_color=COLOR["primary"], border_width=1, border_color=COLOR["border"])
        self.back.pack(side="left")
        self.create = ctk.CTkButton(footer, text="СТВОРИТИ КОПІЮ", command=on_backup,
                                   fg_color=COLOR["primary"], hover_color=COLOR["primary_hover"])
        self.create.pack(side="right")

    def update_status(self, values, message="", busy=False):
        for key, field in self.fields.items():
            field.configure(text=values.get(key, "—"))
        self.message.configure(text=message)
        self.create.configure(state="disabled" if busy else "normal")
