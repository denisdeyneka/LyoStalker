"""Reusable UI components shared by authenticated screens."""

import customtkinter as ctk
import tkinter as tk

from lyostalker.auth import AuthenticatedUser
from lyostalker.ui_theme import COLOR, ELEMENT, FONT_FAMILY, FONT_SIZE


class UserBadge(ctk.CTkFrame):
    """Compact identity badge; deliberately excludes internal IDs and secrets."""

    def __init__(self, parent: tk.Misc) -> None:
        super().__init__(
            parent,
            width=ELEMENT["user_badge_width"],
            height=ELEMENT["user_badge_height"],
            fg_color=COLOR["surface"],
            corner_radius=ELEMENT["field_radius"],
            border_width=1,
            border_color=COLOR["border"],
        )
        self.grid_propagate(False)
        self.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(
            self,
            text="●",
            text_color=COLOR["primary"],
            font=(FONT_FAMILY, FONT_SIZE["user_icon"], "bold"),
        ).grid(row=0, column=0, padx=(12, 8), pady=8)
        self.name_label = ctk.CTkLabel(
            self,
            text="",
            text_color=COLOR["text"],
            font=(FONT_FAMILY, FONT_SIZE["user_name"], "bold"),
            anchor="w",
        )
        self.name_label.grid(row=0, column=1, sticky="ew", padx=(0, 14), pady=8)
        self.role_label = ctk.CTkLabel(
            self,
            text="",
            text_color=COLOR["muted"],
            font=(FONT_FAMILY, FONT_SIZE["user_role"]),
            anchor="w",
        )
        self.role_label.grid(row=0, column=2, sticky="e", padx=(0, 12), pady=8)

    def set_user(self, user: AuthenticatedUser | None) -> None:
        """Show the user's name and a subdued lowercase role label."""
        self.name_label.configure(text=user.display_name if user else "")
        self.role_label.configure(text=f"· {user.role.lower()}" if user else "")
