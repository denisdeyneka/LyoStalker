"""Continuous discovery and manual assignment of BLE loggers."""

import customtkinter as ctk
import tkinter as tk
from collections.abc import Callable
from typing import Any

from lyostalker.models import LoggerDevice, PressureDevice
from lyostalker.ui_theme import COLOR, ELEMENT, FONT_FAMILY, FONT_SIZE


class LoggerRow(ctk.CTkFrame):
    def __init__(self, parent: tk.Misc, mac: str, on_change: Callable[[], None]) -> None:
        super().__init__(parent, fg_color=COLOR["surface"], corner_radius=ELEMENT["field_radius"], border_width=1, border_color=COLOR["border"])
        self.mac = mac
        self.selected = tk.BooleanVar(master=self, value=False)
        self.in_product = tk.BooleanVar(master=self, value=False)
        self.shelf = tk.StringVar(master=self, value="")
        self.note = tk.StringVar(master=self, value="")
        self._on_change = on_change

        widths = (0.45, 2.1, 0.9, 0.85, 0.9, 1.05, 0.72, 1.35, 1.0)
        for column, weight in enumerate(widths):
            self.grid_columnconfigure(column, weight=max(1, round(weight * 10)))

        self.checkbox = ctk.CTkCheckBox(self, text="", variable=self.selected, command=self._selection_changed, width=30, checkbox_width=20, checkbox_height=20, corner_radius=5, fg_color=COLOR["primary"], hover_color=COLOR["primary_hover"], border_color=COLOR["border"])
        self.checkbox.grid(row=0, column=0, rowspan=2, padx=(12, 5), pady=8)

        identity = ctk.CTkFrame(self, fg_color="transparent")
        identity.grid(row=0, column=1, rowspan=2, sticky="ew", padx=6, pady=6)
        self.serial_label = ctk.CTkLabel(identity, text="Серійний номер не визначено", text_color=COLOR["text"], font=(FONT_FAMILY, FONT_SIZE["field"], "bold"), anchor="w")
        self.serial_label.pack(fill="x")
        ctk.CTkLabel(identity, text=f"MAC: {mac}", text_color=COLOR["muted"], font=(FONT_FAMILY, FONT_SIZE["description"]), anchor="w").pack(fill="x")

        self.temperature_label = self._value_label(2)
        self.rssi_label = self._value_label(3)
        self.battery_label = self._value_label(4)

        self.product_switch = ctk.CTkSwitch(self, text="Так", variable=self.in_product, onvalue=True, offvalue=False, command=on_change, switch_width=36, switch_height=20, progress_color=COLOR["primary"], button_color=COLOR["surface"], button_hover_color=COLOR["border"], font=(FONT_FAMILY, FONT_SIZE["description"]))
        self.product_switch.grid(row=0, column=5, rowspan=2, sticky="w", padx=5, pady=7)
        self.in_product.trace_add("write", self._update_probe_label)

        self.shelf_combo = ctk.CTkComboBox(self, values=[""] + [str(number) for number in range(1, 9)], variable=self.shelf, state="readonly", height=ELEMENT["field_height"], corner_radius=ELEMENT["field_radius"], border_color=COLOR["border"], fg_color=COLOR["surface"], font=(FONT_FAMILY, FONT_SIZE["field"]), dropdown_font=(FONT_FAMILY, FONT_SIZE["field"]), button_color=COLOR["primary"], button_hover_color=COLOR["primary_hover"], command=lambda _value: on_change())
        self.shelf_combo.set("")
        self.shelf_combo.grid(row=0, column=6, rowspan=2, sticky="ew", padx=5, pady=7)

        self.note_entry = ctk.CTkEntry(self, textvariable=self.note, height=ELEMENT["field_height"], corner_radius=ELEMENT["field_radius"], border_color=COLOR["border"], fg_color=COLOR["surface"], font=(FONT_FAMILY, FONT_SIZE["field"]), placeholder_text="Примітки")
        self.note_entry.grid(row=0, column=7, rowspan=2, sticky="ew", padx=5, pady=7)
        self.note.trace_add("write", lambda *_args: on_change())

        self.status_label = self._value_label(8)
        self._update_controls()

    def _value_label(self, column: int) -> ctk.CTkLabel:
        label = ctk.CTkLabel(self, text="—", text_color=COLOR["text"], font=(FONT_FAMILY, FONT_SIZE["field"]), anchor="w")
        label.grid(row=0, column=column, rowspan=2, sticky="ew", padx=5, pady=7)
        return label

    def _selection_changed(self) -> None:
        self._update_controls()
        self._on_change()

    def _update_probe_label(self, *_args: Any) -> None:
        self.product_switch.configure(text="Так" if self.in_product.get() else "Ні")

    def _update_controls(self) -> None:
        enabled = self.selected.get()
        self.configure(fg_color=COLOR["surface"] if enabled else COLOR["menu_hover"], border_color=COLOR["primary"] if enabled else COLOR["border"])
        state = "normal" if enabled else "disabled"
        self.product_switch.configure(state=state)
        self.shelf_combo.configure(state="readonly" if enabled else "disabled")
        self.note_entry.configure(state=state)

    def update_device(self, device: LoggerDevice, label_for_device: Callable[[str], str], status: str) -> None:
        self.serial_label.configure(text=label_for_device(self.mac))
        self.temperature_label.configure(text="—" if device.temperature is None else f"{device.temperature:.1f} °C")
        self.rssi_label.configure(text="—" if device.rssi is None else f"{device.rssi} dBm")
        self.battery_label.configure(text="—" if device.voltage is None else f"{device.voltage:.2f} V")
        self.status_label.configure(text=status, text_color=COLOR["primary"] if status == "У мережі" else COLOR["error"] if status == "Не в мережі" else COLOR["muted"])

    def placement(self) -> dict[str, Any]:
        return {
            "in_product": bool(self.in_product.get()),
            "shelf": self.shelf.get().strip(),
            "note": self.note.get().strip(),
        }


class PressureRow(ctk.CTkFrame):
    """Selectable PCG-750 entry discovered through the ESP32 receiver."""

    def __init__(self, parent: tk.Misc, serial_number: str, on_change: Callable[[], None]) -> None:
        super().__init__(parent, fg_color=COLOR["surface"], corner_radius=ELEMENT["field_radius"], border_width=1, border_color=COLOR["border"])
        self.serial_number = serial_number
        self.selected = tk.BooleanVar(master=self, value=False)
        self._on_change = on_change
        self.checkbox = ctk.CTkCheckBox(self, text="", variable=self.selected, command=self._selection_changed, width=30, checkbox_width=20, checkbox_height=20, corner_radius=5, fg_color=COLOR["primary"], hover_color=COLOR["primary_hover"], border_color=COLOR["border"])
        self.checkbox.grid(row=0, column=0, padx=(12, 8), pady=9)
        self.identity_label = ctk.CTkLabel(self, text=f"Varian PCG-750 · № {serial_number}", text_color=COLOR["text"], font=(FONT_FAMILY, FONT_SIZE["field"], "bold"), anchor="w")
        self.identity_label.grid(row=0, column=1, sticky="ew", padx=8, pady=8)
        self.value_label = ctk.CTkLabel(self, text="Тиск: очікування", text_color=COLOR["text"], font=(FONT_FAMILY, FONT_SIZE["field"]), anchor="w")
        self.value_label.grid(row=0, column=2, sticky="ew", padx=8, pady=8)
        self.status_label = ctk.CTkLabel(self, text="Очікування", text_color=COLOR["muted"], font=(FONT_FAMILY, FONT_SIZE["field"]), anchor="w")
        self.status_label.grid(row=0, column=3, sticky="ew", padx=8, pady=8)
        for column, weight in enumerate((1, 8, 3, 2)):
            self.grid_columnconfigure(column, weight=weight)

    def _selection_changed(self) -> None:
        self.configure(fg_color=COLOR["surface"] if self.selected.get() else COLOR["menu_hover"], border_color=COLOR["primary"] if self.selected.get() else COLOR["border"])
        self._on_change()

    def update_device(self, device: PressureDevice, status: str) -> None:
        title = device.model or device.product or "Varian PCG-750"
        identity = "серійний номер не визначено" if self.serial_number == "unknown" else f"№ {self.serial_number}"
        self.identity_label.configure(text=f"{title} · {identity}")
        pressure = "—" if device.pressure_mbar is None else f"{device.pressure_mbar:.4f} mbar"
        self.value_label.configure(text=f"Тиск: {pressure}")
        color = COLOR["primary"] if status == "У мережі" else COLOR["error"] if status == "Не в мережі" else COLOR["muted"]
        self.status_label.configure(text=status, text_color=color)


class LoggerSelectionScreen(ctk.CTkFrame):
    def __init__(self, parent: tk.Misc, on_back: Callable[[], None], on_rescan: Callable[[], None], on_confirm: Callable[[], None]) -> None:
        super().__init__(parent, fg_color=COLOR["background"], corner_radius=0)
        self._rows: dict[str, LoggerRow] = {}
        self._pressure_rows: dict[str, PressureRow] = {}
        self._search_active = False

        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=ELEMENT["menu_outer_padding"], pady=(24, 10))
        ctk.CTkLabel(header, text="ВИБІР ТА ПРИЗНАЧЕННЯ РЕЄСТРАТОРІВ", text_color=COLOR["text"], font=(FONT_FAMILY, FONT_SIZE["menu_title"], "bold"), anchor="w").pack(anchor="w")
        self.error_label = ctk.CTkLabel(header, text="", text_color=COLOR["error"], font=(FONT_FAMILY, FONT_SIZE["description"]), anchor="w", justify="left", wraplength=1100)
        self.error_label.pack(fill="x", pady=(4, 0))

        search_card = ctk.CTkFrame(self, fg_color=COLOR["surface"], corner_radius=ELEMENT["corner_radius"], border_width=1, border_color=COLOR["border"])
        search_card.pack(fill="x", padx=ELEMENT["menu_outer_padding"], pady=(0, 10))
        self.search_title = ctk.CTkLabel(search_card, text="Пошук логерів", text_color=COLOR["primary"], font=(FONT_FAMILY, FONT_SIZE["section"], "bold"), anchor="w")
        self.search_title.pack(side="left", padx=18, pady=12)
        self.search_status = ctk.CTkLabel(search_card, text="Пошук ще не розпочато", text_color=COLOR["muted"], font=(FONT_FAMILY, FONT_SIZE["field"]), anchor="e")
        self.search_status.pack(side="right", padx=18, pady=12)

        table_card = ctk.CTkFrame(self, fg_color=COLOR["surface"], corner_radius=ELEMENT["corner_radius"], border_width=1, border_color=COLOR["border"])
        table_card.pack(fill="both", expand=True, padx=ELEMENT["menu_outer_padding"], pady=(0, 12))
        for column, weight in enumerate((1, 22, 9, 9, 9, 12, 8, 14, 11)):
            table_card.grid_columnconfigure(column, weight=weight)
        headings = ("Обрати", "Серійний номер", "Температура", "Рівень сигналу", "Батарея", "Розташування щупу", "Полиця", "Примітки", "Стан зв’язку")
        for column, text in enumerate(headings):
            ctk.CTkLabel(table_card, text=text, text_color=COLOR["muted"], font=(FONT_FAMILY, FONT_SIZE["description"], "bold"), anchor="w").grid(row=0, column=column, sticky="ew", padx=7, pady=(12, 6))
        self.list_frame = ctk.CTkScrollableFrame(table_card, fg_color="transparent", corner_radius=0, scrollbar_button_color=COLOR["border"], scrollbar_button_hover_color=COLOR["muted"])
        self.list_frame.grid(row=1, column=0, columnspan=len(headings), sticky="nsew", padx=8, pady=(0, 8))
        table_card.grid_rowconfigure(1, weight=1)
        for column, weight in enumerate((1, 22, 9, 9, 9, 12, 8, 14, 11)):
            self.list_frame.grid_columnconfigure(column, weight=weight)
        self.empty_label = ctk.CTkLabel(self.list_frame, text="Пошук триває. Регістратори ще не знайдені.", text_color=COLOR["muted"], font=(FONT_FAMILY, FONT_SIZE["field"]))
        self.empty_label.grid(row=0, column=0, columnspan=len(headings), sticky="ew", pady=28)
        self.pressure_section_label = ctk.CTkLabel(self.list_frame, text="ДАТЧИКИ ТИСКУ", text_color=COLOR["primary"], font=(FONT_FAMILY, FONT_SIZE["section"], "bold"), anchor="w")
        self.pressure_section_label.grid_remove()
        self.pressure_hint_label = ctk.CTkLabel(self.list_frame, text="", text_color=COLOR["muted"], font=(FONT_FAMILY, FONT_SIZE["description"]), anchor="w", justify="left", wraplength=900)
        self.pressure_hint_label.grid_remove()

        buttons = ctk.CTkFrame(self, fg_color="transparent")
        buttons.pack(fill="x", padx=ELEMENT["menu_outer_padding"], pady=(0, 20))
        ctk.CTkButton(buttons, text="←  НАЗАД", command=on_back, height=ELEMENT["button_height"], corner_radius=ELEMENT["field_radius"], fg_color=COLOR["surface"], hover_color=COLOR["menu_hover"], text_color=COLOR["primary"], border_width=1, border_color=COLOR["border"], font=(FONT_FAMILY, FONT_SIZE["button"], "bold")).pack(side="left")
        ctk.CTkButton(buttons, text="ПОВТОРИТИ ПОШУК", command=on_rescan, height=ELEMENT["button_height"], corner_radius=ELEMENT["field_radius"], fg_color=COLOR["surface"], hover_color=COLOR["menu_hover"], text_color=COLOR["primary"], border_width=1, border_color=COLOR["border"], font=(FONT_FAMILY, FONT_SIZE["button"], "bold")).pack(side="left", padx=10)
        ctk.CTkButton(buttons, text="ПІДТВЕРДИТИ ВИБІР", command=on_confirm, height=ELEMENT["button_height"], corner_radius=ELEMENT["field_radius"], fg_color=COLOR["primary"], hover_color=COLOR["primary_hover"], text_color=COLOR["surface"], font=(FONT_FAMILY, FONT_SIZE["button"], "bold")).pack(side="right")

    def begin_search(self) -> None:
        self._search_active = True
        self.search_title.configure(text="Пошук логерів")
        self.search_status.configure(text=f"Пошук триває · знайдено: {len(self._rows)}")
        self.empty_label.configure(text="Пошук триває. Регістратори ще не знайдені.")

    def stop_search(self) -> None:
        self._search_active = False
        self.search_title.configure(text="Пошук логерів")
        self.search_status.configure(text=f"Пошук призупинено · знайдено: {len(self._rows)}")

    def reset_configuration(self) -> None:
        for row in self._rows.values():
            row.destroy()
        self._rows.clear()
        for row in self._pressure_rows.values():
            row.destroy()
        self._pressure_rows.clear()
        self.pressure_section_label.grid_remove()
        self.pressure_hint_label.grid_remove()
        self.empty_label.configure(text="Пошук триває. Регістратори ще не знайдені.")
        self.empty_label.grid(row=0, column=0, columnspan=9, sticky="ew", pady=28)
        self.search_status.configure(text="Пошук ще не розпочато")

    def update_devices(self, devices: dict[str, LoggerDevice], label_for_device: Callable[[str], str], status_for_device: Callable[[str], str], pressure_devices: dict[str, PressureDevice] | None = None, pressure_status_for_device: Callable[[str], str] | None = None, pressure_hint: str | None = None) -> None:
        for mac, device in devices.items():
            row = self._rows.get(mac)
            if row is None:
                row = LoggerRow(self.list_frame, mac, self._update_count)
                self._rows[mac] = row
                row.grid(row=len(self._rows), column=0, columnspan=9, sticky="ew", pady=3)
                if len(self._rows) == 1:
                    self.empty_label.grid_remove()
            row.update_device(device, label_for_device, status_for_device(mac))
        pressure_devices = pressure_devices or {}
        pressure_status_for_device = pressure_status_for_device or (lambda _serial: "Очікування")
        # Preserve the selection when the receiver learns the serial number.
        provisional = self._pressure_rows.get("unknown")
        if provisional and "unknown" not in pressure_devices and len(pressure_devices) == 1:
            serial = next(iter(pressure_devices))
            if serial not in self._pressure_rows:
                selected = provisional.selected.get()
                self._pressure_rows.pop("unknown").destroy()
                replacement = PressureRow(self.list_frame, serial, lambda current=serial: self._pressure_selected(current))
                replacement.selected.set(selected)
                replacement._selection_changed()
                self._pressure_rows[serial] = replacement
        pressure_start_row = len(self._rows) + 1
        self.pressure_section_label.grid(row=pressure_start_row, column=0, columnspan=9, sticky="ew", padx=10, pady=(20, 6))
        if pressure_hint is None:
            pressure_hint = f"Знайдено датчиків: {len(pressure_devices)}" if pressure_devices else "Пошук PCG-750 через RS-232…"
        self.pressure_hint_label.configure(text=pressure_hint)
        self.pressure_hint_label.grid(row=pressure_start_row + 1, column=0, columnspan=9, sticky="ew", padx=10, pady=(0, 6))
        if not self._rows and pressure_devices:
            self.empty_label.configure(text="BLE-логери не знайдені. Доступні датчики тиску показані нижче.")
            self.empty_label.grid(row=0, column=0, columnspan=9, sticky="ew", pady=14)
        for index, (serial_number, device) in enumerate(pressure_devices.items()):
            row = self._pressure_rows.get(serial_number)
            if row is None:
                row = PressureRow(self.list_frame, serial_number, lambda current=serial_number: self._pressure_selected(current))
                self._pressure_rows[serial_number] = row
            row.grid(row=pressure_start_row + index + 2, column=0, columnspan=9, sticky="ew", pady=3)
            row.update_device(device, pressure_status_for_device(serial_number))
        for serial_number in set(self._pressure_rows) - set(pressure_devices):
            self._pressure_rows.pop(serial_number).destroy()
        self._update_count()

    def _pressure_selected(self, selected_serial: str) -> None:
        selected_row = self._pressure_rows.get(selected_serial)
        if selected_row is not None and selected_row.selected.get():
            for serial, row in self._pressure_rows.items():
                if serial != selected_serial and row.selected.get():
                    row.selected.set(False)
                    row.configure(fg_color=COLOR["menu_hover"], border_color=COLOR["border"])
        self._update_count()

    def _update_count(self) -> None:
        state = "Пошук триває" if self._search_active else "Пошук призупинено"
        self.search_status.configure(text=f"{state} · логерів: {len(self._rows)} · датчиків тиску: {len(self._pressure_rows)}")
        if not self._rows:
            if self._pressure_rows:
                self.empty_label.configure(text="BLE-логери не знайдені. Доступні датчики тиску показані нижче.")
            elif self._search_active:
                self.empty_label.configure(text="Пошук триває. Регістратори ще не знайдені.")

    def show_validation_error(self, message: str) -> None:
        self.error_label.configure(text=message)

    def clear_validation_error(self) -> None:
        self.error_label.configure(text="")

    def get_selection(self) -> tuple[list[str], dict[str, dict[str, Any]], list[str]]:
        selected = [mac for mac, row in self._rows.items() if row.selected.get()]
        placements = {mac: self._rows[mac].placement() for mac in selected}
        selected_pressure = [serial for serial, row in self._pressure_rows.items() if row.selected.get()]
        return selected, placements, selected_pressure
