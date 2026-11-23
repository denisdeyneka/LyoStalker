"""CustomTkinter form for preparing a lyophilizer load."""

import customtkinter as ctk
import tkinter as tk
from collections.abc import Callable

from lyostalker.ui_theme import COLOR, ELEMENT, FONT_FAMILY, FONT_SIZE


class LoadInfoScreen(ctk.CTkFrame):
    def __init__(
        self,
        parent: tk.Misc,
        on_back: Callable[[], None],
        on_next: Callable[[], None],
    ) -> None:
        super().__init__(parent, fg_color=COLOR["background"], corner_radius=0)
        self.values = {
            "product": tk.StringVar(master=self),
            "batch": tk.StringVar(master=self),
            "notes": tk.StringVar(master=self),
        }
        self.cycle_id = tk.StringVar(master=self, value="Буде присвоєно під час запуску")

        self.card = ctk.CTkFrame(
            self,
            width=ELEMENT["load_form_width"],
            height=ELEMENT["load_form_height"],
            fg_color=COLOR["surface"],
            corner_radius=ELEMENT["corner_radius"],
            border_width=1,
            border_color=COLOR["border"],
        )
        self.card.pack_propagate(False)
        self.card.place(relx=0.5, rely=0.5, anchor="center")

        content = ctk.CTkFrame(self.card, fg_color="transparent")
        content.pack(
            fill="x",
            padx=ELEMENT["load_form_padding_x"],
            pady=ELEMENT["load_form_padding_y"],
        )
        content.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(
            content,
            text="ВІДОМОСТІ ПРО ЗАВАНТАЖЕННЯ",
            text_color=COLOR["text"],
            font=(FONT_FAMILY, FONT_SIZE["load_title"], "bold"),
        ).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 22))

        labels = {
            "cycle_id": "ID циклу",
            "product": "Препарат *",
            "batch": "Серія *",
            "notes": "Примітки",
        }
        self.entries: dict[str, ctk.CTkEntry] = {}
        for row, key in enumerate(("cycle_id", "product", "batch", "notes"), start=1):
            ctk.CTkLabel(
                content,
                text=labels[key],
                text_color=COLOR["text"],
                font=(FONT_FAMILY, FONT_SIZE["field"]),
                anchor="w",
                width=132,
            ).grid(row=row, column=0, sticky="w", padx=(0, 18), pady=8)

            variable = self.cycle_id if key == "cycle_id" else self.values[key]
            entry = ctk.CTkEntry(
                content,
                textvariable=variable,
                height=ELEMENT["field_height"],
                corner_radius=ELEMENT["field_radius"],
                border_color=COLOR["border"],
                fg_color=COLOR["surface"],
                text_color=COLOR["muted"] if key == "cycle_id" else COLOR["text"],
                font=(FONT_FAMILY, FONT_SIZE["field"]),
                state="disabled" if key == "cycle_id" else "normal",
            )
            entry.grid(row=row, column=1, sticky="ew", pady=8)
            self.entries[key] = entry

        self.error_label = ctk.CTkLabel(
            content,
            text="",
            text_color=COLOR["error"],
            font=(FONT_FAMILY, FONT_SIZE["field"]),
            anchor="w",
            justify="left",
            wraplength=ELEMENT["load_form_width"] - 2 * ELEMENT["load_form_padding_x"],
        )
        self.error_label.grid(row=5, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        self.error_label.grid_remove()

        buttons = ctk.CTkFrame(content, fg_color="transparent")
        buttons.grid(row=6, column=0, columnspan=2, sticky="ew", pady=(22, 0))
        buttons.grid_columnconfigure(0, weight=1)
        buttons.grid_columnconfigure(1, weight=1)
        ctk.CTkButton(
            buttons,
            text="НАЗАД",
            command=on_back,
            height=ELEMENT["button_height"],
            corner_radius=ELEMENT["field_radius"],
            fg_color=COLOR["surface"],
            hover_color=COLOR["menu_hover"],
            text_color=COLOR["primary"],
            border_width=1,
            border_color=COLOR["border"],
            font=(FONT_FAMILY, FONT_SIZE["button"], "bold"),
        ).grid(row=0, column=0, sticky="ew", padx=(0, 8))
        ctk.CTkButton(
            buttons,
            text="ДАЛІ",
            command=on_next,
            height=ELEMENT["button_height"],
            corner_radius=ELEMENT["field_radius"],
            fg_color=COLOR["primary"],
            hover_color=COLOR["primary_hover"],
            text_color=COLOR["surface"],
            font=(FONT_FAMILY, FONT_SIZE["button"], "bold"),
        ).grid(row=0, column=1, sticky="ew", padx=(8, 0))

    def set_cycle_id(self, cycle_id: str) -> None:
        self.cycle_id.set(cycle_id)

    def get_values(self) -> dict[str, str]:
        """Return user-entered values unchanged, especially the batch number."""
        return {key: variable.get() for key, variable in self.values.items()}

    def show_validation_error(self, message: str) -> None:
        self.error_label.configure(text=message)
        self.error_label.grid()

    def clear_validation_error(self) -> None:
        self.error_label.configure(text="")
        self.error_label.grid_remove()
