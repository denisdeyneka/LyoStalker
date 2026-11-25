"""Account list and embedded forms for local administrator account management."""

import customtkinter as ctk
import tkinter as tk
from collections.abc import Callable

from lyostalker.services.user_accounts import AccountView, ROLES
from lyostalker.ui_theme import COLOR, ELEMENT, FONT_FAMILY, FONT_SIZE


class AccountForm(ctk.CTkFrame):
    """Embedded create/edit form; it stays inside the account screen."""

    def __init__(self, parent: tk.Misc) -> None:
        super().__init__(parent, fg_color="transparent", corner_radius=0)
        card = ctk.CTkFrame(self, fg_color=COLOR["surface"], corner_radius=ELEMENT["corner_radius"], border_width=1, border_color=COLOR["border"])
        card.pack(fill="x", padx=ELEMENT["menu_outer_padding"], pady=12)
        card.grid_columnconfigure(1, weight=1)
        self.title = ctk.CTkLabel(card, text="Новий користувач", text_color=COLOR["text"], font=(FONT_FAMILY, FONT_SIZE["section"], "bold"))
        self.title.grid(row=0, column=0, columnspan=2, sticky="w", padx=22, pady=(20, 18))
        self.first = tk.StringVar(self)
        self.last = tk.StringVar(self)
        for index, (label, variable) in enumerate((("Ім'я", self.first), ("Прізвище", self.last)), start=1):
            ctk.CTkLabel(card, text=label, text_color=COLOR["text"], font=(FONT_FAMILY, FONT_SIZE["field"])).grid(row=index, column=0, sticky="w", padx=(22, 12), pady=7)
            ctk.CTkEntry(card, textvariable=variable, height=ELEMENT["field_height"], corner_radius=ELEMENT["field_radius"], border_color=COLOR["border"], fg_color=COLOR["surface"], font=(FONT_FAMILY, FONT_SIZE["field"])).grid(row=index, column=1, sticky="ew", padx=(0, 22), pady=7)
        ctk.CTkLabel(card, text="Роль", text_color=COLOR["text"], font=(FONT_FAMILY, FONT_SIZE["field"])).grid(row=3, column=0, sticky="w", padx=(22, 12), pady=7)
        self.role = ctk.CTkComboBox(card, values=list(ROLES), state="readonly", height=ELEMENT["field_height"], corner_radius=ELEMENT["field_radius"], border_color=COLOR["border"], fg_color=COLOR["surface"], font=(FONT_FAMILY, FONT_SIZE["field"]), dropdown_font=(FONT_FAMILY, FONT_SIZE["field"]), button_color=COLOR["primary"], button_hover_color=COLOR["surface"])
        self.role.grid(row=3, column=1, sticky="ew", padx=(0, 22), pady=7)
        buttons = ctk.CTkFrame(card, fg_color="transparent")
        buttons.grid(row=4, column=0, columnspan=2, sticky="ew", padx=22, pady=(18, 20))
        buttons.grid_columnconfigure((0, 1), weight=1)
        ctk.CTkButton(buttons, text="СКАСУВАТИ", command=self._cancel, height=ELEMENT["button_height"], corner_radius=ELEMENT["field_radius"], fg_color=COLOR["surface"], hover_color=COLOR["menu_hover"], text_color=COLOR["primary"], border_width=1, border_color=COLOR["border"], font=(FONT_FAMILY, FONT_SIZE["button"], "bold")).grid(row=0, column=0, sticky="ew", padx=(0, 6))
        self.save_button = ctk.CTkButton(buttons, text="СТВОРИТИ", command=self._save, height=ELEMENT["button_height"], corner_radius=ELEMENT["field_radius"], fg_color=COLOR["primary"], hover_color=COLOR["primary_hover"], text_color=COLOR["surface"], font=(FONT_FAMILY, FONT_SIZE["button"], "bold"))
        self.save_button.grid(row=0, column=1, sticky="ew", padx=(6, 0))
        self._on_save: Callable[[str, str, str], bool] | None = None
        self._on_cancel: Callable[[], None] | None = None

    def prepare(self, account: AccountView | None, on_save: Callable[[str, str, str], bool], on_cancel: Callable[[], None]) -> None:
        self.title.configure(text="Новий користувач" if account is None else "Дані користувача")
        self.first.set(account.first_name if account else "")
        self.last.set(account.last_name if account else "")
        self.role.set(account.role if account else "OPERATOR")
        self.save_button.configure(text="СТВОРИТИ" if account is None else "ЗБЕРЕГТИ")
        self._on_save, self._on_cancel = on_save, on_cancel

    def _cancel(self) -> None:
        if self._on_cancel:
            self._on_cancel()

    def _save(self) -> None:
        if self._on_save and self._on_save(self.first.get(), self.last.get(), self.role.get()):
            self._cancel()


class AccountConfirmation(ctk.CTkFrame):
    """Inline confirmation panel for account actions; creates no window."""

    def __init__(self, parent: tk.Misc, on_cancel: Callable[[], None]) -> None:
        super().__init__(parent, fg_color="transparent", corner_radius=0)
        self._on_cancel = on_cancel
        self._on_confirm: Callable[[], None] | None = None
        card = ctk.CTkFrame(self, fg_color=COLOR["surface"], corner_radius=ELEMENT["corner_radius"], border_width=1, border_color=COLOR["border"])
        card.pack(fill="x", padx=ELEMENT["menu_outer_padding"], pady=12)
        self.message = ctk.CTkLabel(card, text="", text_color=COLOR["text"], font=(FONT_FAMILY, FONT_SIZE["section"], "bold"), wraplength=760, justify="left", anchor="w")
        self.message.pack(fill="x", padx=22, pady=(22, 18))
        buttons = ctk.CTkFrame(card, fg_color="transparent")
        buttons.pack(fill="x", padx=22, pady=(0, 20))
        buttons.grid_columnconfigure((0, 1), weight=1)
        ctk.CTkButton(buttons, text="СКАСУВАТИ", command=on_cancel, height=ELEMENT["button_height"], corner_radius=ELEMENT["field_radius"], fg_color=COLOR["surface"], hover_color=COLOR["menu_hover"], text_color=COLOR["primary"], border_width=1, border_color=COLOR["border"], font=(FONT_FAMILY, FONT_SIZE["button"], "bold")).grid(row=0, column=0, sticky="ew", padx=(0, 6))
        self.confirm_button = ctk.CTkButton(buttons, text="ПІДТВЕРДИТИ", command=self._confirm, height=ELEMENT["button_height"], corner_radius=ELEMENT["field_radius"], fg_color=COLOR["primary"], hover_color=COLOR["primary_hover"], text_color=COLOR["surface"], font=(FONT_FAMILY, FONT_SIZE["button"], "bold"))
        self.confirm_button.grid(row=0, column=1, sticky="ew", padx=(6, 0))

    def prepare(self, message: str, action_label: str, on_confirm: Callable[[], None]) -> None:
        self.message.configure(text=message)
        self.confirm_button.configure(text=action_label)
        self._on_confirm = on_confirm

    def _confirm(self) -> None:
        if self._on_confirm:
            self._on_confirm()
        self._on_cancel()


class AccountManagementScreen(ctk.CTkFrame):
    def __init__(self, parent: tk.Misc, on_back: Callable[[], None], on_create: Callable[[], None], on_edit: Callable[[AccountView], None], on_toggle: Callable[[AccountView], None], on_reset: Callable[[AccountView], None]) -> None:
        super().__init__(parent, fg_color=COLOR["background"], corner_radius=0)
        self._on_edit, self._on_toggle, self._on_reset = on_edit, on_toggle, on_reset
        self._accounts: list[AccountView] = []
        self._selected_id: str | None = None
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=ELEMENT["menu_outer_padding"], pady=(26, 14))
        ctk.CTkLabel(header, text="УПРАВЛІННЯ ОБЛІКОВИМИ ЗАПИСАМИ", text_color=COLOR["text"], font=(FONT_FAMILY, FONT_SIZE["menu_title"], "bold"), anchor="w").pack(anchor="w")
        self.notice = ctk.CTkLabel(header, text="", text_color=COLOR["muted"], font=(FONT_FAMILY, FONT_SIZE["description"]), anchor="w", justify="left", wraplength=1000)
        self.notice.pack(fill="x", pady=(6, 0))
        tools = ctk.CTkFrame(self, fg_color="transparent")
        tools.pack(fill="x", padx=ELEMENT["menu_outer_padding"], pady=(0, 14))
        self.tools = tools
        self.search = ctk.CTkEntry(tools, placeholder_text="Пошук за ім’ям або прізвищем", height=ELEMENT["field_height"], corner_radius=ELEMENT["field_radius"], border_color=COLOR["border"], fg_color=COLOR["surface"], font=(FONT_FAMILY, FONT_SIZE["field"]))
        self.search.pack(side="left", fill="x", expand=True, padx=(0, 12))
        self.search.bind("<KeyRelease>", lambda _event: self.refresh(self._accounts, self._current_user_id))
        ctk.CTkButton(tools, text="+", command=on_create, width=ELEMENT["field_height"], height=ELEMENT["field_height"], corner_radius=ELEMENT["field_radius"], fg_color=COLOR["primary"], hover_color=COLOR["primary_hover"], text_color=COLOR["surface"], font=(FONT_FAMILY, 22, "bold")).pack(side="right")
        self.list_frame = ctk.CTkScrollableFrame(self, fg_color=COLOR["surface"], corner_radius=ELEMENT["corner_radius"], scrollbar_button_color=COLOR["border"], scrollbar_button_hover_color=COLOR["muted"])
        self.list_frame.pack(fill="both", expand=True, padx=ELEMENT["menu_outer_padding"], pady=(0, 12))
        self.actions = ctk.CTkFrame(self, fg_color="transparent")
        self.actions.pack(fill="x", padx=ELEMENT["menu_outer_padding"], pady=(0, 20))
        self.edit_button = self._action(self.actions, "РЕДАГУВАТИ", on_edit, 0)
        self.toggle_button = self._action(self.actions, "ЗАБЛОКУВАТИ", on_toggle, 1)
        self.reset_button = self._action(self.actions, "СКИНУТИ ПАРОЛЬ", on_reset, 2)
        self.back_button = ctk.CTkButton(self.actions, text="←  НАЗАД", command=on_back, height=ELEMENT["button_height"], corner_radius=ELEMENT["field_radius"], fg_color=COLOR["surface"], hover_color=COLOR["menu_hover"], text_color=COLOR["primary"], border_width=1, border_color=COLOR["border"], font=(FONT_FAMILY, FONT_SIZE["button"], "bold"))
        self.back_button.grid(row=1, column=0, sticky="w", pady=(10, 0))
        self._current_user_id = ""
        self._buttons = (self.edit_button, self.toggle_button, self.reset_button)
        self.form = AccountForm(self)
        self.confirmation = AccountConfirmation(self, self.show_list)
        self._update_actions()

    def show_notice(self, message: str, *, is_error: bool = False) -> None:
        self.notice.configure(text=message, text_color=COLOR["error"] if is_error else COLOR["muted"])

    def show_confirmation(self, message: str, action_label: str, on_confirm: Callable[[], None]) -> None:
        self._hide_main_content()
        self.form.pack_forget()
        self.confirmation.prepare(message, action_label, on_confirm)
        self.confirmation.pack(fill="both", expand=True, padx=ELEMENT["menu_outer_padding"], pady=(0, 20))

    def show_editor(self, account: AccountView | None, on_save: Callable[[str, str, str], bool]) -> None:
        self._hide_main_content()
        self.confirmation.pack_forget()
        self.form.prepare(account, on_save, self.show_list)
        self.form.pack(fill="both", expand=True, padx=ELEMENT["menu_outer_padding"], pady=(0, 20))

    def show_list(self) -> None:
        self.form.pack_forget()
        self.confirmation.pack_forget()
        self.tools.pack(fill="x", padx=ELEMENT["menu_outer_padding"], pady=(0, 14))
        self.list_frame.pack(fill="both", expand=True, padx=ELEMENT["menu_outer_padding"], pady=(0, 12))
        self.actions.pack(fill="x", padx=ELEMENT["menu_outer_padding"], pady=(0, 20))

    def _hide_main_content(self) -> None:
        self.tools.pack_forget()
        self.list_frame.pack_forget()
        self.actions.pack_forget()

    def _action(self, parent: ctk.CTkFrame, text: str, callback: Callable[[AccountView], None], column: int) -> ctk.CTkButton:
        button = ctk.CTkButton(parent, text=text, command=lambda: self._run_action(callback), height=ELEMENT["button_height"], corner_radius=ELEMENT["field_radius"], fg_color=COLOR["primary"], hover_color=COLOR["primary_hover"], text_color=COLOR["surface"], font=(FONT_FAMILY, FONT_SIZE["button"], "bold"))
        button.grid(row=0, column=column, sticky="ew", padx=(0 if column == 0 else 6, 6))
        parent.grid_columnconfigure(column, weight=1)
        return button

    def _run_action(self, callback: Callable[[AccountView], None]) -> None:
        account = self.selected
        if account is not None:
            callback(account)

    @property
    def selected(self) -> AccountView | None:
        return next((row for row in self._accounts if row.user_id == self._selected_id), None)

    def refresh(self, accounts: list[AccountView], current_user_id: str) -> None:
        self._accounts, self._current_user_id = accounts, current_user_id
        if not any(row.user_id == self._selected_id for row in accounts):
            self._selected_id = None
        for child in self.list_frame.winfo_children():
            child.destroy()
        query = self.search.get().strip().casefold()
        shown = [row for row in accounts if query in row.display_name.casefold()]
        for row in shown:
            selected = row.user_id == self._selected_id
            item = ctk.CTkButton(self.list_frame, text="", command=lambda uid=row.user_id: self._select(uid), height=62, corner_radius=ELEMENT["field_radius"], fg_color=COLOR["menu_hover"] if selected else COLOR["surface"], hover_color=COLOR["menu_hover"], border_width=1, border_color=COLOR["primary"] if selected else COLOR["border"])
            item.pack(fill="x", padx=4, pady=4)
            text = f"{row.display_name}     {row.role}     {'Активна' if row.active else 'Заблокована'}"
            if row.user_id == current_user_id:
                text += "     · Поточний користувач"
            item.configure(text=text, text_color=COLOR["text"], font=(FONT_FAMILY, FONT_SIZE["field"], "bold" if selected else "normal"), anchor="w")
        if not shown:
            ctk.CTkLabel(self.list_frame, text="Користувачів не знайдено", text_color=COLOR["muted"], font=(FONT_FAMILY, FONT_SIZE["field"])).pack(pady=24)
        self._update_actions()

    def _select(self, user_id: str) -> None:
        self._selected_id = user_id
        self.refresh(self._accounts, self._current_user_id)

    def _update_actions(self) -> None:
        account = self.selected
        allowed = account is not None and account.user_id != self._current_user_id
        for button in self._buttons:
            button.configure(state="normal" if allowed else "disabled")
        if account is not None:
            self.toggle_button.configure(text="ЗАБЛОКУВАТИ" if account.active else "АКТИВУВАТИ")
