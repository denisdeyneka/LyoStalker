"""Role-aware main menu for LyoStalker."""

import customtkinter as ctk
import tkinter as tk
from collections.abc import Callable

from lyostalker.ui_theme import COLOR, ELEMENT, FONT_FAMILY, FONT_SIZE
from lyostalker.screens.measurement_columns import MeasurementHeader, column_width, configure_table_style
from tkinter import ttk


class MenuTile(ctk.CTkFrame):
    """Clickable menu card that reuses the shared LyoStalker visual tokens."""

    def __init__(
        self,
        parent: tk.Misc,
        *,
        icon: str,
        title: str,
        description: str,
        command: Callable[[], None],
        status: str | None = None,
    ) -> None:
        super().__init__(
            parent,
            height=ELEMENT["menu_tile_height"],
            fg_color=COLOR["surface"],
            corner_radius=ELEMENT["corner_radius"],
            border_width=1,
            border_color=COLOR["border"],
        )
        self.grid_propagate(False)
        self._command = command

        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        icon_frame = ctk.CTkFrame(
            self,
            width=ELEMENT["menu_icon_size"],
            height=ELEMENT["menu_icon_size"],
            fg_color=COLOR["icon_background"],
            corner_radius=ELEMENT["corner_radius"],
        )
        icon_frame.grid(row=0, column=0, sticky="n", padx=(18, 14), pady=20)
        icon_frame.grid_propagate(False)
        icon_frame.grid_rowconfigure(0, weight=1)
        icon_frame.grid_columnconfigure(0, weight=1)
        icon_label = ctk.CTkLabel(
            icon_frame,
            text=icon,
            text_color=COLOR["primary"],
            font=("Segoe UI Symbol", FONT_SIZE["menu_icon"]),
        )
        icon_label.grid(row=0, column=0)

        content = ctk.CTkFrame(self, fg_color="transparent")
        content.grid(row=0, column=1, sticky="nsew", padx=(0, 18), pady=16)
        content.grid_columnconfigure(0, weight=1)

        title_row = ctk.CTkFrame(content, fg_color="transparent")
        title_row.grid(row=0, column=0, sticky="ew")
        title_row.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            title_row,
            text=title,
            text_color=COLOR["text"],
            font=(FONT_FAMILY, FONT_SIZE["menu_item"], "bold"),
            anchor="w",
        ).grid(row=0, column=0, sticky="ew")
        if status:
            ctk.CTkLabel(
                title_row,
                text=status,
                text_color=COLOR["primary"],
                font=(FONT_FAMILY, FONT_SIZE["menu_status"], "bold"),
            ).grid(row=0, column=1, sticky="e", padx=(8, 0))

        ctk.CTkLabel(
            content,
            text=description,
            text_color=COLOR["muted"],
            font=(FONT_FAMILY, FONT_SIZE["menu_description"]),
            anchor="w",
            justify="left",
            wraplength=ELEMENT["menu_description_width"],
        ).grid(row=1, column=0, sticky="ew", pady=(7, 0))

        self._bind_click_and_hover(self)

    def _bind_click_and_hover(self, widget: tk.Misc) -> None:
        widget.bind("<ButtonPress-1>", self._on_press, add="+")
        widget.bind("<ButtonRelease-1>", self._on_release, add="+")
        widget.bind("<Enter>", self._on_enter, add="+")
        widget.bind("<Leave>", self._on_leave, add="+")
        for child in widget.winfo_children():
            self._bind_click_and_hover(child)

    def _on_press(self, _event: tk.Event) -> str:
        self.configure(fg_color=COLOR["menu_pressed"], border_color=COLOR["primary"])
        return "break"

    def _on_release(self, _event: tk.Event) -> str:
        pointer_x, pointer_y = self.winfo_pointerxy()
        target = self.winfo_containing(pointer_x, pointer_y)
        if target is not None and self._is_descendant(target):
            self.configure(fg_color=COLOR["menu_hover"], border_color=COLOR["primary"])
            self._command()
        else:
            self.configure(fg_color=COLOR["surface"], border_color=COLOR["border"])
        return "break"

    def _on_enter(self, _event: tk.Event) -> None:
        self.configure(fg_color=COLOR["menu_hover"], border_color=COLOR["primary"])

    def _on_leave(self, event: tk.Event) -> None:
        pointer_x, pointer_y = self.winfo_pointerxy()
        target = self.winfo_containing(pointer_x, pointer_y)
        if target is None or not self._is_descendant(target):
            self.configure(fg_color=COLOR["surface"], border_color=COLOR["border"])

    def _is_descendant(self, widget: tk.Misc) -> bool:
        parent = widget
        while parent is not None:
            if parent == self:
                return True
            parent = getattr(parent, "master", None)
        return False


class MainMenuScreen(ctk.CTkFrame):
    """Two-column menu with an optional unfinished-cycle recovery tile."""

    def __init__(
        self,
        parent: tk.Misc,
        *,
        on_monitoring: Callable[[], None],
        on_vacuum_test: Callable[[], None],
        on_cycle_archive: Callable[[], None],
        on_settings: Callable[[], None],
        on_audit_trail: Callable[[], None],
        on_account_management: Callable[[], None],
        on_continue_monitoring: Callable[[], None],
        on_logout: Callable[[], None],
        on_backups: Callable[[], None],
    ) -> None:
        super().__init__(parent, fg_color=COLOR["background"], corner_radius=0)
        self._on_continue_monitoring = on_continue_monitoring
        self.recovery_tile: MenuTile | None = None

        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=ELEMENT["menu_outer_padding"], pady=(26, 16))
        ctk.CTkLabel(
            header,
            text="ГОЛОВНЕ МЕНЮ",
            text_color=COLOR["text"],
            font=(FONT_FAMILY, FONT_SIZE["menu_title"], "bold"),
            anchor="w",
        ).pack(anchor="w")
        ctk.CTkLabel(
            header,
            text="Оберіть розділ для роботи",
            text_color=COLOR["muted"],
            font=(FONT_FAMILY, FONT_SIZE["description"]),
            anchor="w",
        ).pack(anchor="w", pady=(4, 0))

        self.tile_area = ctk.CTkScrollableFrame(
            self,
            fg_color="transparent",
            corner_radius=0,
            scrollbar_button_color=COLOR["border"],
            scrollbar_button_hover_color=COLOR["muted"],
        )
        self.tile_area.pack(
            fill="both",
            expand=True,
            padx=ELEMENT["menu_outer_padding"] - 8,
            pady=(0, 20),
        )
        for column in range(2):
            self.tile_area.grid_columnconfigure(column, weight=1)

        self.tiles = [
            MenuTile(
                self.tile_area,
                icon="◉",
                title="Моніторинг ліофілізації",
                description="Створення нового циклу та запуск моніторингу.",
                command=on_monitoring,
            ),
            MenuTile(
                self.tile_area,
                icon="◌",
                title="Вакуум-тест",
                description="Спеціальний режим контролю вакууму під час тесту.",
                command=on_vacuum_test,
                status="В РОЗРОБЦІ",
            ),
            MenuTile(
                self.tile_area,
                icon="▤",
                title="Архів циклів",
                description="Перегляд завершених циклів, вимірювань і звітів.",
                command=on_cycle_archive,
            ),
            MenuTile(
                self.tile_area,
                icon="⚙",
                title="Налаштування",
                description="Параметри програми та моніторингу.",
                command=on_settings,
            ),
            MenuTile(
                self.tile_area,
                icon="≡",
                title="Аудиторський слід",
                description="Перегляд значущих дій користувачів.",
                command=on_audit_trail,
            ),
            MenuTile(
                self.tile_area,
                icon="♙",
                title="Управління обліковими записами",
                description="Користувачі, ролі та скидання паролів.",
                command=on_account_management,
            ),
            MenuTile(self.tile_area, icon="▣", title="Резервне копіювання",
                     description="Стан резервних копій та ручне копіювання.", command=on_backups),
        ]
        for index, tile in enumerate(self.tiles):
            self._place_tile(tile, index)

        footer = ctk.CTkFrame(self, fg_color="transparent")
        footer.pack(
            side="bottom",
            fill="x",
            padx=ELEMENT["menu_outer_padding"],
            pady=(0, 20),
        )
        self.live_card = ctk.CTkFrame(self, fg_color=COLOR["surface"], corner_radius=ELEMENT["corner_radius"],
                                      border_width=1, border_color=COLOR["border"])
        configure_table_style(self)
        live_bar = ctk.CTkFrame(self.live_card, fg_color="transparent")
        live_bar.pack(fill="x", padx=16, pady=(8, 6))
        self.live_text = ctk.CTkLabel(live_bar, text="", text_color=COLOR["primary"],
                                      font=(FONT_FAMILY, FONT_SIZE["section"], "bold"), anchor="w")
        self.live_text.pack(side="left", fill="x", expand=True)
        ctk.CTkButton(live_bar, text="ДО МОНІТОРИНГУ", command=on_continue_monitoring,
                      fg_color=COLOR["primary"], hover_color=COLOR["primary_hover"],
                      height=ELEMENT["button_height"]).pack(side="right")
        self.live_headers = MeasurementHeader(self.live_card)
        self.live_headers.pack(fill="x", padx=16)
        self.live_table = ttk.Treeview(self.live_card, show="headings", height=1, style="MeasurementLive.Treeview")
        self.live_table.pack(fill="x", padx=16, pady=(0, 8))
        self.live_table.configure(show="")
        self._live_columns = ()
        self.live_scroll = ttk.Scrollbar(self.live_card, orient="horizontal", command=self._scroll_live)
        self.live_scroll.pack(fill="x", padx=16, pady=(0, 8))
        self.live_table.configure(xscrollcommand=self._update_live_scroll)
        ctk.CTkButton(
            footer,
            text="←  Вийти",
            command=on_logout,
            width=150,
            height=ELEMENT["field_height"],
            corner_radius=ELEMENT["field_radius"],
            fg_color=COLOR["surface"],
            hover_color=COLOR["menu_hover"],
            text_color=COLOR["primary"],
            border_width=1,
            border_color=COLOR["border"],
            font=(FONT_FAMILY, FONT_SIZE["button"], "bold"),
        ).pack(anchor="w")

    def _place_tile(self, tile: MenuTile, index: int) -> None:
        tile.grid(
            row=index // 2,
            column=index % 2,
            sticky="nsew",
            padx=8,
            pady=8,
        )

    def set_live_summary(self, summary: str | None, headers=None, values=None) -> None:
        if summary is None:
            self.live_card.pack_forget()
        else:
            self.live_text.configure(text=summary)
            if headers is not None:
                columns = tuple(headers)
                if columns != self._live_columns:
                    self.live_table.configure(columns=columns)
                    for column in columns:
                        self.live_table.column(column, width=column_width(column),
                                               minwidth=column_width(column), stretch=False, anchor="center")
                    self._live_columns = columns
                self.live_headers.set_headers(headers)
                rows = self.live_table.get_children()
                if rows:
                    self.live_table.item(rows[0], values=values or [])
                else:
                    self.live_table.insert("", "end", values=values or [])
            self.live_card.pack(side="bottom", fill="x", padx=ELEMENT["menu_outer_padding"], pady=(0, 10))

    def _scroll_live(self, *args):
        self.live_table.xview(*args)
        self.live_headers.xview(*args)

    def _update_live_scroll(self, first, last):
        self.live_scroll.set(first, last)
        self.live_headers.xview_moveto(float(first))

    def set_recovery_available(self, available: bool) -> None:
        """Show the recovery entry only when application state requests it."""
        if available and self.recovery_tile is None:
            self.recovery_tile = MenuTile(
                self.tile_area,
                icon="↻",
                title="Продовжити моніторинг",
                description="Відновлення незавершеного циклу моніторингу.",
                command=self._on_continue_monitoring,
            )
            self._place_tile(self.recovery_tile, len(self.tiles))
        elif not available and self.recovery_tile is not None:
            self.recovery_tile.destroy()
            self.recovery_tile = None
