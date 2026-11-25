"""CustomTkinter form for preparing a lyophilizer load."""

import customtkinter as ctk
import tkinter as tk
from collections.abc import Callable
from typing import TypedDict

from lyostalker.ui_theme import COLOR, ELEMENT, FONT_FAMILY, FONT_SIZE


class SeriesFormValue(TypedDict):
    batch: str
    quantity: str


class LoadInfoValues(TypedDict):
    product: str
    series: list[SeriesFormValue]
    notes: str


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
            "notes": tk.StringVar(master=self),
        }
        self.cycle_id = tk.StringVar(master=self, value="Буде присвоєно під час запуску")
        self.series_values: list[tuple[tk.StringVar, tk.StringVar]] = []
        self.series_entries: list[tuple[ctk.CTkEntry, ctk.CTkEntry]] = []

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
        self.card.place(relx=0.5, rely=0.542, anchor="center")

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
        ).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 10))

        self._add_label(content, "ID циклу", row=1)
        self.entries: dict[str, ctk.CTkEntry] = {}
        self.entries["cycle_id"] = self._make_entry(
            content,
            row=1,
            variable=self.cycle_id,
            text_color=COLOR["muted"],
            state="disabled",
        )

        self._add_label(content, "Препарат *", row=2)
        self.entries["product"] = self._make_entry(
            content,
            row=2,
            variable=self.values["product"],
        )

        self._add_label(content, "Серії *", row=3, sticky="nw")
        self._create_series_table(content)

        self._add_label(content, "Примітки", row=4)
        self.entries["notes"] = self._make_entry(
            content,
            row=4,
            variable=self.values["notes"],
        )

        self.error_label = ctk.CTkLabel(
            content,
            text="",
            text_color=COLOR["error"],
            font=(FONT_FAMILY, FONT_SIZE["field"]),
            anchor="w",
            justify="left",
            wraplength=ELEMENT["load_form_width"] - 2 * ELEMENT["load_form_padding_x"],
        )
        self.error_label.grid(row=5, column=0, columnspan=2, sticky="ew", pady=(5, 0))
        self.error_label.grid_remove()

        buttons = ctk.CTkFrame(content, fg_color="transparent")
        buttons.grid(row=6, column=0, columnspan=2, sticky="ew", pady=(12, 0))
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

        self.add_series_row()

    def _add_label(
        self,
        parent: ctk.CTkFrame,
        text: str,
        *,
        row: int,
        sticky: str = "w",
    ) -> None:
        ctk.CTkLabel(
            parent,
            text=text,
            text_color=COLOR["text"],
            font=(FONT_FAMILY, FONT_SIZE["field"]),
            anchor="w",
            width=132,
        ).grid(row=row, column=0, sticky=sticky, padx=(0, 18), pady=3)

    def _make_entry(
        self,
        parent: ctk.CTkFrame,
        *,
        row: int,
        variable: tk.StringVar,
        text_color: str | None = None,
        state: str = "normal",
    ) -> ctk.CTkEntry:
        entry = ctk.CTkEntry(
            parent,
            textvariable=variable,
            height=ELEMENT["field_height"],
            corner_radius=ELEMENT["field_radius"],
            border_color=COLOR["border"],
            fg_color=COLOR["surface"],
            text_color=text_color or COLOR["text"],
            font=(FONT_FAMILY, FONT_SIZE["field"]),
            state=state,
        )
        entry.grid(row=row, column=1, sticky="ew", pady=3)
        return entry

    def _create_series_table(self, parent: ctk.CTkFrame) -> None:
        panel = ctk.CTkFrame(parent, fg_color="transparent")
        panel.grid(row=3, column=1, sticky="ew")
        panel.grid_columnconfigure(0, weight=1)

        header = ctk.CTkFrame(panel, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", pady=(0, 4))
        header.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            header,
            text="Серія",
            text_color=COLOR["muted"],
            font=(FONT_FAMILY, FONT_SIZE["description"], "bold"),
            anchor="w",
        ).grid(row=0, column=0, sticky="ew", padx=(4, 6))
        ctk.CTkLabel(
            header,
            text="Кількість",
            text_color=COLOR["muted"],
            font=(FONT_FAMILY, FONT_SIZE["description"], "bold"),
            anchor="w",
            width=ELEMENT["series_quantity_width"],
        ).grid(row=0, column=1, sticky="w", padx=(0, 6))
        ctk.CTkLabel(header, text="", width=ELEMENT["series_action_width"]).grid(row=0, column=2)
        ctk.CTkLabel(header, text="", width=ELEMENT["series_action_width"]).grid(row=0, column=3)

        self.series_list = ctk.CTkScrollableFrame(
            panel,
            height=ELEMENT["series_list_height"],
            fg_color=COLOR["surface"],
            corner_radius=ELEMENT["field_radius"],
            scrollbar_button_color=COLOR["border"],
            scrollbar_button_hover_color=COLOR["muted"],
        )
        self.series_list._parent_frame.configure(height=ELEMENT["series_list_height"])
        self.series_list._parent_frame.grid_propagate(False)
        self.series_list.grid(row=1, column=0, sticky="ew")

    def add_series_row(self, after_index: int | None = None) -> None:
        new_values = (tk.StringVar(master=self), tk.StringVar(master=self))
        if after_index is None:
            self.series_values.append(new_values)
            new_index = len(self.series_values) - 1
        else:
            new_index = after_index + 1
            self.series_values.insert(new_index, new_values)
        self._render_series_rows()
        self.series_entries[new_index][0].focus_set()

    def remove_series_row(self, index: int) -> None:
        if len(self.series_values) <= 1:
            return
        self.series_values.pop(index)
        self._render_series_rows()

    def _render_series_rows(self) -> None:
        for child in self.series_list.winfo_children():
            child.destroy()
        self.series_entries.clear()

        for index, (batch_var, quantity_var) in enumerate(self.series_values):
            row = ctk.CTkFrame(self.series_list, fg_color="transparent")
            row.pack(fill="x", pady=1)
            row.grid_columnconfigure(0, weight=1)

            batch_entry = ctk.CTkEntry(
                row,
                textvariable=batch_var,
                placeholder_text="Номер серії",
                height=ELEMENT["series_row_height"],
                corner_radius=ELEMENT["field_radius"],
                border_color=COLOR["border"],
                fg_color=COLOR["surface"],
                text_color=COLOR["text"],
                placeholder_text_color=COLOR["placeholder"],
                font=(FONT_FAMILY, FONT_SIZE["field"]),
            )
            batch_entry.grid(row=0, column=0, sticky="ew", padx=(0, 6))
            quantity_entry = ctk.CTkEntry(
                row,
                textvariable=quantity_var,
                placeholder_text="0",
                width=ELEMENT["series_quantity_width"],
                height=ELEMENT["series_row_height"],
                corner_radius=ELEMENT["field_radius"],
                border_color=COLOR["border"],
                fg_color=COLOR["surface"],
                text_color=COLOR["text"],
                placeholder_text_color=COLOR["placeholder"],
                font=(FONT_FAMILY, FONT_SIZE["field"]),
            )
            quantity_entry.grid(row=0, column=1, sticky="ew", padx=(0, 6))
            ctk.CTkButton(
                row,
                text="+",
                command=lambda row_index=index: self.add_series_row(row_index),
                width=ELEMENT["series_action_width"],
                height=ELEMENT["series_row_height"],
                corner_radius=ELEMENT["field_radius"],
                fg_color=COLOR["primary"],
                hover_color=COLOR["primary_hover"],
                text_color=COLOR["surface"],
                font=(FONT_FAMILY, FONT_SIZE["button"], "bold"),
            ).grid(row=0, column=2, padx=(0, 4))
            if index:
                ctk.CTkButton(
                    row,
                    text="−",
                    command=lambda row_index=index: self.remove_series_row(row_index),
                    width=ELEMENT["series_action_width"],
                    height=ELEMENT["series_row_height"],
                    corner_radius=ELEMENT["field_radius"],
                    fg_color=COLOR["menu_hover"],
                    hover_color=COLOR["border"],
                    text_color=COLOR["muted"],
                    font=(FONT_FAMILY, FONT_SIZE["button"], "bold"),
                ).grid(row=0, column=3)
            else:
                ctk.CTkLabel(row, text="", width=ELEMENT["series_action_width"]).grid(
                    row=0, column=3
                )
            self.series_entries.append((batch_entry, quantity_entry))

    def set_cycle_id(self, cycle_id: str) -> None:
        self.cycle_id.set(cycle_id)

    def get_values(self) -> LoadInfoValues:
        """Return the series lines separately and keep their identifiers as text."""
        return {
            "product": self.values["product"].get(),
            "series": [
                {"batch": batch.get(), "quantity": quantity.get()}
                for batch, quantity in self.series_values
            ],
            "notes": self.values["notes"].get(),
        }

    def show_validation_error(self, message: str) -> None:
        self.error_label.configure(text=message)
        self.error_label.grid()

    def clear_validation_error(self) -> None:
        self.error_label.configure(text="")
        self.error_label.grid_remove()
