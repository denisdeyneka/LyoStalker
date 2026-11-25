"""Welcome and sign-in screen."""

import customtkinter as ctk
import tkinter as tk
from collections.abc import Callable

from lyostalker.auth import AuthenticatedUser
from lyostalker.services.user_accounts import AccountView
from lyostalker.ui_theme import COLOR, ELEMENT, FONT_FAMILY, FONT_SIZE


class WelcomeScreen(ctk.CTkFrame):
    def __init__(self, parent: tk.Misc, on_login, users: list[AccountView] | None = None) -> None:
        super().__init__(parent, fg_color=COLOR["background"], corner_radius=0)
        self._user_ids: dict[str, str] = {}
        self._accounts_by_id: dict[str, AccountView] = {}
        self._password_setup_required = False
        self._build_card(on_login, users or [])

    def _build_card(self, on_login, users: list[AccountView]) -> None:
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
            values=[],
            state="readonly",
            command=self._on_user_selected,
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

        self.login_hint = ctk.CTkLabel(
            content,
            text="",
            text_color=COLOR["muted"],
            font=(FONT_FAMILY, FONT_SIZE["description"]),
            justify="left",
            wraplength=ELEMENT["card_width"] - 2 * ELEMENT["card_padding_x"],
        )
        self.login_hint.pack(fill="x", pady=(0, 12))

        self.login_button = ctk.CTkButton(
            content,
            text="УВІЙТИ",
            command=on_login,
            height=ELEMENT["button_height"],
            corner_radius=ELEMENT["field_radius"],
            fg_color=COLOR["primary"],
            hover_color=COLOR["primary_hover"],
            text_color=COLOR["surface"],
            font=(FONT_FAMILY, FONT_SIZE["button"], "bold"),
        )
        self.login_button.pack(fill="x")
        self.password_entry.bind("<Return>", lambda _event: on_login())
        self.set_users(users)

    def set_users(self, users: list[AccountView]) -> None:
        labels: list[str] = []
        self._user_ids.clear()
        self._accounts_by_id.clear()
        name_counts: dict[str, int] = {}
        for user in users:
            name_counts[user.display_name] = name_counts.get(user.display_name, 0) + 1
        for user in users:
            label = user.display_name
            if name_counts[label] > 1:
                label = f"{label} · {user.user_id[:6]}"
            labels.append(label)
            self._user_ids[label] = user.user_id
            self._accounts_by_id[user.user_id] = user
        self.user_selector.configure(values=labels)
        self.user_selector.set(labels[0] if labels else "")
        self._update_login_action()

    def _on_user_selected(self, _label: str) -> None:
        self.clear_password()
        self._update_login_action()

    def _update_login_action(self) -> None:
        user_id = self._user_ids.get(self.user_selector.get(), "")
        account = self._accounts_by_id.get(user_id)
        self._password_setup_required = bool(account and account.needs_password)
        if self._password_setup_required:
            self.password_entry.configure(state="disabled", placeholder_text="Пароль ще не встановлено")
            self.login_hint.configure(
                text="Для цього облікового запису пароль ще не встановлено. Натисніть «СТВОРИТИ ПАРОЛЬ», щоб продовжити."
            )
            self.login_button.configure(text="СТВОРИТИ ПАРОЛЬ")
        else:
            self.password_entry.configure(state="normal", placeholder_text="Пароль")
            self.login_hint.configure(text="")
            self.login_button.configure(text="УВІЙТИ")

    def get_credentials(self) -> tuple[str, str]:
        """Return the selected internal account ID and entered password."""
        user_id = self._user_ids.get(self.user_selector.get(), "")
        return user_id, "" if self._password_setup_required else self.password_entry.get()

    def clear_password(self) -> None:
        setup_required = self._password_setup_required
        self.password_entry.configure(state="normal")
        self.password_entry.delete(0, "end")
        if setup_required:
            self.password_entry.configure(state="disabled")


class PasswordSetupDialog(ctk.CTkToplevel):
    def __init__(self, parent: tk.Misc, user: AuthenticatedUser, on_save: Callable[[str, str], bool]) -> None:
        super().__init__(parent)
        self.title("Створення пароля")
        self.geometry("440x340")
        self.resizable(False, False)
        self.configure(fg_color=COLOR["background"])
        self.transient(parent.winfo_toplevel())
        self._on_save = on_save
        card = ctk.CTkFrame(self, fg_color=COLOR["surface"], corner_radius=ELEMENT["corner_radius"], border_width=1, border_color=COLOR["border"])
        card.pack(fill="both", expand=True, padx=18, pady=18)
        card.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(card, text=f"Вітаємо, {user.first_name}", text_color=COLOR["text"], font=(FONT_FAMILY, FONT_SIZE["section"], "bold")).grid(row=0, column=0, sticky="w", padx=22, pady=(20, 6))
        ctk.CTkLabel(card, text="Створіть пароль для першого входу (6–10 літер або цифр).", text_color=COLOR["muted"], font=(FONT_FAMILY, FONT_SIZE["description"]), wraplength=370, justify="left").grid(row=1, column=0, sticky="w", padx=22, pady=(0, 14))
        self.password = ctk.CTkEntry(card, placeholder_text="Новий пароль", show="•", height=ELEMENT["field_height"], corner_radius=ELEMENT["field_radius"], border_color=COLOR["border"], fg_color=COLOR["surface"], font=(FONT_FAMILY, FONT_SIZE["field"]))
        self.password.grid(row=2, column=0, sticky="ew", padx=22, pady=6)
        self.confirmation = ctk.CTkEntry(card, placeholder_text="Підтвердьте пароль", show="•", height=ELEMENT["field_height"], corner_radius=ELEMENT["field_radius"], border_color=COLOR["border"], fg_color=COLOR["surface"], font=(FONT_FAMILY, FONT_SIZE["field"]))
        self.confirmation.grid(row=3, column=0, sticky="ew", padx=22, pady=6)
        self.error = ctk.CTkLabel(card, text="", text_color=COLOR["error"], font=(FONT_FAMILY, FONT_SIZE["description"]), anchor="w", wraplength=370, justify="left")
        self.error.grid(row=4, column=0, sticky="ew", padx=22, pady=(2, 4))
        ctk.CTkButton(card, text="ЗБЕРЕГТИ ПАРОЛЬ", command=self._save, height=ELEMENT["button_height"], corner_radius=ELEMENT["field_radius"], fg_color=COLOR["primary"], hover_color=COLOR["primary_hover"], text_color=COLOR["surface"], font=(FONT_FAMILY, FONT_SIZE["button"], "bold")).grid(row=5, column=0, sticky="ew", padx=22, pady=(6, 20))
        self.password.bind("<Return>", lambda _event: self._save())
        self.confirmation.bind("<Return>", lambda _event: self._save())
        self.update_idletasks()
        self._center_on_screen(parent.winfo_toplevel())
        self.grab_set()
        self.lift()
        self.focus_force()

    def _center_on_screen(self, owner: tk.Misc) -> None:
        owner.update_idletasks()
        self.update_idletasks()
        width, height = self.winfo_width(), self.winfo_height()
        screen_x, screen_y = self.winfo_vrootx(), self.winfo_vrooty()
        screen_width, screen_height = self.winfo_vrootwidth(), self.winfo_vrootheight()
        max_x = screen_x + max(0, screen_width - width)
        max_y = screen_y + max(0, screen_height - height)
        x = min(max(screen_x + (screen_width - width) // 2, screen_x), max_x)
        y = min(max(screen_y + (screen_height - height) // 2, screen_y), max_y)

        # Bypass CTk's geometry scaling for screen coordinates, then account
        # for native window-frame offsets so the visible dialog is centered.
        target_x = screen_x + screen_width // 2
        target_y = screen_y + screen_height // 2
        for _ in range(3):
            self.tk.call("wm", "geometry", self._w, f"+{x}+{y}")
            self.update_idletasks()
            actual_x = self.winfo_rootx() + self.winfo_width() // 2
            actual_y = self.winfo_rooty() + self.winfo_height() // 2
            delta_x, delta_y = actual_x - target_x, actual_y - target_y
            if delta_x == 0 and delta_y == 0:
                break
            x = min(max(x - delta_x, screen_x), max_x)
            y = min(max(y - delta_y, screen_y), max_y)

    def _save(self) -> None:
        if self._on_save(self.password.get(), self.confirmation.get()):
            self.destroy()

