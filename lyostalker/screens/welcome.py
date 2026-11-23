"""Welcome and sign-in screen."""

import customtkinter as ctk
import tkinter as tk

from lyostalker.auth import available_users
from lyostalker.ui_theme import COLOR, ELEMENT, FONT_FAMILY, FONT_SIZE


class WelcomeScreen(ctk.CTkFrame):
    def __init__(self, parent: tk.Misc, on_login) -> None:
        super().__init__(parent, fg_color=COLOR["background"], corner_radius=0)
        self._build_card(on_login)

    def _build_card(self, on_login) -> None:
        users = available_users()
        card = ctk.CTkFrame(
            self,
            width=ELEMENT["card_width"],
            fg_color=COLOR["surface"],
            corner_radius=ELEMENT["corner_radius"],
            border_width=1,
            border_color=COLOR["border"],
        )
        card.place(relx=0.5, rely=0.5, anchor="center")
        card.grid_columnconfigure(0, weight=1)

        content = ctk.CTkFrame(card, fg_color="transparent")
        content.pack(
            fill="x",
            padx=ELEMENT["card_padding_x"],
            pady=ELEMENT["card_padding_y"],
        )
        content.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            content,
            text="ТОВ БІОЛІК ФАРМА",
            text_color=COLOR["primary"],
            font=(FONT_FAMILY, FONT_SIZE["company"], "bold"),
        ).pack(pady=(0, 8))

        ctk.CTkLabel(
            content,
            text="LyoStalker",
            text_color=COLOR["text"],
            font=(FONT_FAMILY, FONT_SIZE["title"], "bold"),
        ).pack(pady=(0, 8))

        ctk.CTkLabel(
            content,
            text="Система моніторингу параметрів під час ліофілізації",
            text_color=COLOR["muted"],
            font=(FONT_FAMILY, FONT_SIZE["description"]),
            justify="center",
            wraplength=ELEMENT["card_width"] - 2 * ELEMENT["card_padding_x"],
        ).pack(pady=(0, 28))

        divider = ctk.CTkFrame(content, height=1, fg_color=COLOR["border"])
        divider.pack(fill="x", pady=(0, 22))

        ctk.CTkLabel(
            content,
            text="Авторизація користувача",
            text_color=COLOR["text"],
            font=(FONT_FAMILY, FONT_SIZE["section"], "bold"),
        ).pack(pady=(0, 16))

        self.user_selector = ctk.CTkComboBox(
            content,
            values=[user.display_name for user in users],
            state="readonly",
            height=ELEMENT["field_height"],
            corner_radius=ELEMENT["field_radius"],
            border_color=COLOR["border"],
            fg_color=COLOR["surface"],
            text_color=COLOR["text"],
            font=(FONT_FAMILY, FONT_SIZE["field"]),
            dropdown_font=(FONT_FAMILY, FONT_SIZE["field"]),
            button_color=COLOR["primary"],
            button_hover_color=COLOR["surface"],
        )
        if users:
            self.user_selector.set(users[0].display_name)
        self.user_selector.pack(fill="x", pady=(0, ELEMENT["spacing"]))

        self.password_entry = ctk.CTkEntry(
            content,
            placeholder_text="Пароль",
            show="•",
            height=ELEMENT["field_height"],
            corner_radius=ELEMENT["field_radius"],
            border_color=COLOR["border"],
            fg_color=COLOR["surface"],
            text_color=COLOR["text"],
            placeholder_text_color=COLOR["placeholder"],
            font=(FONT_FAMILY, FONT_SIZE["field"]),
        )
        self.password_entry.pack(fill="x", pady=(0, 22))

        ctk.CTkButton(
            content,
            text="УВІЙТИ",
            command=on_login,
            height=ELEMENT["button_height"],
            corner_radius=ELEMENT["field_radius"],
            fg_color=COLOR["primary"],
            hover_color=COLOR["primary_hover"],
            text_color=COLOR["surface"],
            font=(FONT_FAMILY, FONT_SIZE["button"], "bold"),
        ).pack(fill="x")
        self.password_entry.bind("<Return>", lambda _event: on_login())

    def get_credentials(self) -> tuple[str, str]:
        """Return the selected display name and entered password."""
        return self.user_selector.get(), self.password_entry.get()

    def clear_password(self) -> None:
        self.password_entry.delete(0, "end")

