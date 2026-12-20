"""Read-only final review of load details and selected logger assignments."""

import customtkinter as ctk
import tkinter as tk
from collections.abc import Callable
from typing import Any

from lyostalker.models import CycleDraft
from lyostalker.ui_theme import COLOR, ELEMENT, FONT_FAMILY, FONT_SIZE


class CycleReviewScreen(ctk.CTkFrame):
    def __init__(self, parent: tk.Misc, on_back: Callable[[], None], on_start: Callable[[], None]) -> None:
        super().__init__(parent, fg_color=COLOR["background"], corner_radius=0)
        self._device_status_labels: dict[str, ctk.CTkLabel] = {}
        self._pressure_status_labels: dict[str, ctk.CTkLabel] = {}
        self._pressure_value_labels: dict[str, ctk.CTkLabel] = {}

        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=ELEMENT["menu_outer_padding"], pady=(24, 10))
        ctk.CTkLabel(header, text="ПЕРЕВІРКА ЗАВАНТАЖЕННЯ", text_color=COLOR["text"], font=(FONT_FAMILY, FONT_SIZE["menu_title"], "bold"), anchor="w").pack(anchor="w")
        self.error_label = ctk.CTkLabel(header, text="", text_color=COLOR["error"], font=(FONT_FAMILY, FONT_SIZE["field"]), anchor="w", justify="left", wraplength=1100)
        self.error_label.pack(fill="x", pady=(5, 0))

        self.content = ctk.CTkScrollableFrame(self, fg_color="transparent", corner_radius=0, scrollbar_button_color=COLOR["border"], scrollbar_button_hover_color=COLOR["muted"])
        self.content.pack(fill="both", expand=True, padx=ELEMENT["menu_outer_padding"], pady=(0, 10))

        buttons = ctk.CTkFrame(self, fg_color="transparent")
        buttons.pack(fill="x", padx=ELEMENT["menu_outer_padding"], pady=(0, 20))
        ctk.CTkButton(buttons, text="←  НАЗАД", command=on_back, height=ELEMENT["button_height"], corner_radius=ELEMENT["field_radius"], fg_color=COLOR["surface"], hover_color=COLOR["menu_hover"], text_color=COLOR["primary"], border_width=1, border_color=COLOR["border"], font=(FONT_FAMILY, FONT_SIZE["button"], "bold")).pack(side="left")
        ctk.CTkButton(buttons, text="ПІДТВЕРДИТИ ТА ПОЧАТИ МОНІТОРИНГ", command=on_start, height=ELEMENT["button_height"], corner_radius=ELEMENT["field_radius"], fg_color=COLOR["primary"], hover_color=COLOR["primary_hover"], text_color=COLOR["surface"], font=(FONT_FAMILY, FONT_SIZE["button"], "bold")).pack(side="right")

    def set_configuration(self, draft: CycleDraft, logger_rows: list[dict[str, Any]], pressure_rows: list[dict[str, Any]] | None = None) -> None:
        for child in self.content.winfo_children():
            child.destroy()
        self._device_status_labels.clear()
        self._pressure_status_labels.clear()
        self._pressure_value_labels.clear()
        self.error_label.configure(text="")

        info = self._section("ВІДОМОСТІ ПРО ЗАВАНТАЖЕННЯ")
        self._key_value(info, "ID циклу", "Буде присвоєно під час запуску моніторингу")
        self._key_value(info, "Препарат", draft.product)
        self._key_value(info, "Примітки", draft.notes or "—")

        series_card = self._section("СЕРІЇ ТА КІЛЬКІСТЬ ПЕРВИННОЇ УПАКОВКИ")
        self._table_header(series_card, ("Серія", "Кількість"), (0.75, 0.25))
        for index, series in enumerate(draft.series):
            self._table_row(series_card, index + 1, (series.batch, str(series.quantity)), (0.75, 0.25))

        device_card = self._section("ПРИЗНАЧЕНІ РЕЄСТРАТОРИ")
        headings = ("Серійний номер", "Полиця", "Розташування щупу", "Примітки", "Стан зв’язку")
        weights = (0.31, 0.13, 0.20, 0.20, 0.16)
        self._table_header(device_card, headings, weights)
        for index, row in enumerate(logger_rows):
            serial = row["serial"]
            if serial == "Серійний номер не визначено":
                serial = f"{serial}\nMAC: {row['mac']}"
            cells = (serial, str(row["shelf"]), "Так" if row["in_product"] else "Ні", row.get("note") or "—", row["status"])
            status = self._table_row(device_card, index + 1, cells, weights)
            self._device_status_labels[row["mac"]] = status[-1]

        pressure_rows = pressure_rows or []
        if pressure_rows:
            pressure_card = self._section("ПРИЗНАЧЕНІ ДАТЧИКИ ТИСКУ")
            weights = (0.42, 0.28, 0.30)
            self._table_header(pressure_card, ("Пристрій", "Тиск", "Стан зв’язку"), weights)
            for index, row in enumerate(pressure_rows):
                cells = (row["label"], row["pressure"], row["status"])
                labels = self._table_row(pressure_card, index + 1, cells, weights)
                self._pressure_value_labels[row["serial_number"]] = labels[1]
                self._pressure_status_labels[row["serial_number"]] = labels[-1]

    def update_device_statuses(self, statuses: dict[str, str], pressure_statuses: dict[str, str] | None = None, pressure_values: dict[str, str] | None = None) -> None:
        for mac, label in self._device_status_labels.items():
            status = statuses.get(mac, "Не в мережі")
            label.configure(text=status, text_color=COLOR["primary"] if status == "У мережі" else COLOR["error"] if status == "Не в мережі" else COLOR["muted"])
        for serial_number, label in self._pressure_status_labels.items():
            status = (pressure_statuses or {}).get(serial_number, "Не в мережі")
            label.configure(text=status, text_color=COLOR["primary"] if status == "У мережі" else COLOR["error"] if status == "Не в мережі" else COLOR["muted"])
        for serial_number, label in self._pressure_value_labels.items():
            label.configure(text=(pressure_values or {}).get(serial_number, "—"))

    def show_validation_error(self, message: str) -> None:
        self.error_label.configure(text=message)

    def _section(self, title: str) -> ctk.CTkFrame:
        card = ctk.CTkFrame(self.content, fg_color=COLOR["surface"], corner_radius=ELEMENT["corner_radius"], border_width=1, border_color=COLOR["border"])
        card.pack(fill="x", pady=(0, 10))
        ctk.CTkLabel(card, text=title, text_color=COLOR["primary"], font=(FONT_FAMILY, FONT_SIZE["section"], "bold"), anchor="w").pack(fill="x", padx=18, pady=(14, 8))
        return card

    def _key_value(self, parent: ctk.CTkFrame, key: str, value: str) -> None:
        row = ctk.CTkFrame(parent, fg_color="transparent")
        row.pack(fill="x", padx=18, pady=4)
        ctk.CTkLabel(row, text=key, width=180, text_color=COLOR["muted"], font=(FONT_FAMILY, FONT_SIZE["field"], "bold"), anchor="w").pack(side="left")
        ctk.CTkLabel(row, text=value, text_color=COLOR["text"], font=(FONT_FAMILY, FONT_SIZE["field"]), anchor="w", justify="left", wraplength=820).pack(side="left", fill="x", expand=True)
        row.pack_configure(pady=(4, 14) if key == "Примітки" else 4)

    def _table_header(self, parent: ctk.CTkFrame, headings: tuple[str, ...], weights: tuple[float, ...]) -> None:
        header = ctk.CTkFrame(parent, fg_color=COLOR["menu_hover"], corner_radius=ELEMENT["field_radius"])
        header.pack(fill="x", padx=14, pady=(0, 4))
        for column, (heading, weight) in enumerate(zip(headings, weights)):
            header.grid_columnconfigure(column, weight=max(1, round(weight * 100)))
            ctk.CTkLabel(header, text=heading, text_color=COLOR["muted"], font=(FONT_FAMILY, FONT_SIZE["description"], "bold"), anchor="w").grid(row=0, column=column, sticky="ew", padx=10, pady=8)

    def _table_row(self, parent: ctk.CTkFrame, index: int, values: tuple[str, ...], weights: tuple[float, ...]) -> tuple[ctk.CTkLabel, ...]:
        row = ctk.CTkFrame(parent, fg_color=COLOR["surface"] if index % 2 else COLOR["menu_hover"], corner_radius=ELEMENT["field_radius"])
        row.pack(fill="x", padx=14, pady=2)
        labels = []
        for column, (value, weight) in enumerate(zip(values, weights)):
            row.grid_columnconfigure(column, weight=max(1, round(weight * 100)))
            label = ctk.CTkLabel(row, text=value, text_color=COLOR["text"], font=(FONT_FAMILY, FONT_SIZE["field"]), anchor="w")
            label.grid(row=0, column=column, sticky="ew", padx=10, pady=8)
            labels.append(label)
        return tuple(labels)
