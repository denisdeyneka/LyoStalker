"""Application coordinator: owns state, service events and screen navigation."""

import math
import queue
import time
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from lyostalker.auth import AuthenticatedUser, authenticate as authenticate_credentials
from lyostalker.config import (
    BAUD_RATE,
    COM_PORT,
    LOGGER_SCAN_SECONDS,
    MAX_HISTORY_RECORDS,
    OFFLINE_TIMEOUT_SECONDS,
    RECORD_INTERVAL_SECONDS,
    UI_REFRESH_MS,
)
from lyostalker.models import CycleDraft, CycleMetadata, HistoryRecord, LoggerDevice
from lyostalker.screens.completed_cycle import CompletedCycleScreen, show_temperature_graph
from lyostalker.screens.components import UserBadge
from lyostalker.screens.load_info import LoadInfoScreen
from lyostalker.screens.logger_selection import LoggerSelectionScreen
from lyostalker.screens.main_menu import MainMenuScreen
from lyostalker.screens.monitor import ADD_COLUMN, MonitorScreen
from lyostalker.screens.welcome import WelcomeScreen
from lyostalker.services.ble_protocol import decode_packet
from lyostalker.services.cycle_storage import CycleStorage
from lyostalker.services.serial_reader import SerialReader
from lyostalker.ui_theme import apply as apply_ui_theme


class LyoStalkerApp:
    def __init__(self, root: tk.Tk, project_dir: Path) -> None:
        self.root = root
        self.project_dir = project_dir
        apply_ui_theme()
        self.storage = CycleStorage(project_dir)
        self.serial_reader = SerialReader(COM_PORT, BAUD_RATE)

        self.devices: dict[str, LoggerDevice] = {}
        self.history: list[HistoryRecord] = []
        self.selected_macs: list[str] = []
        self.logger_placements: dict[str, dict] = {}
        self.pending_load: CycleDraft | None = None
        self.metadata: CycleMetadata | None = None
        self.completed_cycle: dict | None = None
        self.started_at: datetime | None = None
        self.finished_at: datetime | None = None
        self.current_record_time: datetime | None = None
        self.measurement_active = False
        self.esp32_status = "Запуск"
        self.com_status = "Відключено"
        self.scan_started = 0.0
        self.scan_after: str | None = None
        self.update_after: str | None = None
        self.running = True
        self.authenticated_user: AuthenticatedUser | None = None
        self.recovery_cycle_available = False

        self._configure_root()
        self.welcome_screen = WelcomeScreen(root, self.login)
        self.main_menu_screen = MainMenuScreen(
            root,
            on_monitoring=self.prepare_new_cycle,
            on_vacuum_test=self.open_vacuum_test,
            on_cycle_archive=self.open_cycle_archive,
            on_settings=self.open_settings,
            on_audit_trail=self.open_audit_trail,
            on_account_management=self.open_account_management,
            on_continue_monitoring=self.continue_monitoring,
            on_logout=self.logout,
        )
        self.load_info_screen = LoadInfoScreen(
            root,
            self.cancel_load_preparation,
            self.continue_to_scan,
        )
        self.logger_screen = LoggerSelectionScreen(
            root, self.show_load_info, self.start_scan, self.confirm_selection
        )
        self.monitor_screen = MonitorScreen(
            root,
            project_dir,
            self.stop_measurement,
            self.generate_report,
            self.export_data,
            self.show_settings_placeholder,
            self.show_add_logger_placeholder,
        )
        self.completed_screen = CompletedCycleScreen(
            root,
            self.generate_report,
            self.export_data,
            self.prepare_new_cycle,
            self.show_graph,
        )

        self.screens = [
            self.welcome_screen,
            self.main_menu_screen,
            self.load_info_screen,
            self.logger_screen,
            self.monitor_screen,
            self.completed_screen,
        ]
        for screen in self.screens:
            screen.place(x=0, y=0, relwidth=1, relheight=1)
        self.user_badge = UserBadge(root)
        self.user_badge.place_forget()

        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.show_welcome()
        self._schedule_update()

    def _configure_root(self) -> None:
        self.root.title("LyoStalker — моніторинг ліофілізації")
        self.root.geometry("1250x700")
        self.root.minsize(950, 550)
        try:
            self.root.state("zoomed")
        except tk.TclError:
            pass

        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure("Treeview", font=("Arial", 12), rowheight=32, background="#FFFFFF", fieldbackground="#FFFFFF")
        style.configure("Treeview.Heading", font=("Arial", 11, "bold"), padding=(5, 18))
        style.configure("Live.Treeview", font=("Arial", 17, "bold"), foreground="#123B70", rowheight=42)
        style.configure("Live.Treeview.Heading", font=("Arial", 12, "bold"))
        style.configure("TLabelframe.Label", font=("Arial", 13, "bold"))
        style.configure("TLabel", font=("Arial", 12))
        style.configure("Action.TButton", font=("Arial", 12), padding=(14, 10))
        style.configure("Large.TButton", font=("Arial", 18, "bold"), padding=(30, 22))

    def show_screen(self, screen: tk.Misc) -> None:
        screen.tkraise()
        if self.authenticated_user is None or screen is self.welcome_screen:
            self.user_badge.place_forget()
            return
        self.user_badge.set_user(self.authenticated_user)
        self.user_badge.place(relx=1.0, x=-16, y=6, anchor="ne")
        self.user_badge.tkraise()

    def show_welcome(self) -> None:
        self.show_screen(self.welcome_screen)

    def show_main_menu(self) -> None:
        self.main_menu_screen.set_recovery_available(self.recovery_cycle_available)
        self.show_screen(self.main_menu_screen)

    def logout(self) -> None:
        self.authenticated_user = None
        self.welcome_screen.clear_password()
        self.show_welcome()

    def login(self) -> None:
        display_name, password = self.welcome_screen.get_credentials()
        user = authenticate_credentials(display_name, password)
        self.welcome_screen.clear_password()
        if user is None:
            messagebox.showerror("Авторизація", "Невірне ім’я або пароль.")
            return
        self.authenticated_user = user
        if user.role == "ADMIN":
            self.show_main_menu()
        else:
            self.prepare_new_cycle()

    def _show_unavailable_section(self, section_name: str) -> None:
        messagebox.showinfo(
            section_name,
            "Цей розділ ще не реалізований і буде доданий у наступних версіях програми.",
        )

    def open_vacuum_test(self) -> None:
        self._show_unavailable_section("Вакуум-тест — в розробці")

    def open_cycle_archive(self) -> None:
        self._show_unavailable_section("Архів циклів")

    def open_settings(self) -> None:
        self._show_unavailable_section("Налаштування")

    def open_audit_trail(self) -> None:
        self._show_unavailable_section("Аудиторський слід")

    def open_account_management(self) -> None:
        self._show_unavailable_section("Управління обліковими записами")

    def continue_monitoring(self) -> None:
        self._show_unavailable_section("Відновлення незавершеного циклу")

    def show_load_info(self) -> None:
        self.show_screen(self.load_info_screen)

    def prepare_new_cycle(self) -> None:
        self.pending_load = None
        self.load_info_screen.clear_validation_error()
        self.load_info_screen.set_cycle_id("Буде присвоєно під час запуску")
        self.show_load_info()

    def cancel_load_preparation(self) -> None:
        self.pending_load = None
        self.load_info_screen.clear_validation_error()
        self.show_main_menu()

    def continue_to_scan(self) -> None:
        self.pending_load = None
        values = self.load_info_screen.get_values()
        missing_fields = []
        if not values["product"].strip():
            missing_fields.append("Препарат")
        if not values["batch"].strip():
            missing_fields.append("Серію")
        if missing_fields:
            self.load_info_screen.show_validation_error(
                "Заповніть обов’язкові поля: " + ", ".join(missing_fields) + "."
            )
            field_to_focus = "product" if "Препарат" in missing_fields else "batch"
            self.load_info_screen.entries[field_to_focus].focus_set()
            return
        self.load_info_screen.clear_validation_error()
        self.pending_load = CycleDraft(
            product=values["product"],
            batch=values["batch"],
            notes=values["notes"],
        )
        self.start_scan()

    def start_scan(self) -> None:
        self.serial_reader.start()
        self.devices.clear()
        self.scan_started = time.monotonic()
        self.logger_screen.begin_scan(LOGGER_SCAN_SECONDS)
        self.show_screen(self.logger_screen)
        self._scan_tick()

    def _scan_tick(self) -> None:
        if not self.running:
            return
        self._process_messages()
        elapsed = time.monotonic() - self.scan_started
        remaining = max(0, LOGGER_SCAN_SECONDS - elapsed)
        self.logger_screen.update_countdown(math.ceil(remaining))
        if elapsed >= LOGGER_SCAN_SECONDS:
            self.logger_screen.finish_scan(self.devices, self.sensor_label)
            self.scan_after = None
            return
        self.scan_after = self.root.after(200, self._scan_tick)

    def confirm_selection(self) -> None:
        selected, placements = self.logger_screen.get_selection(set(self.devices))
        if not selected:
            messagebox.showwarning("Вибір логерів", "Оберіть хоча б один логер.")
            return
        self.selected_macs = selected
        self.logger_placements = placements
        self.start_measurement()

    def start_measurement(self) -> None:
        if self.pending_load is None:
            return

        try:
            cycle_id = self.storage.allocate_cycle_id()
        except OSError as error:
            messagebox.showerror("ID циклу", f"Не вдалося створити ID циклу: {error}")
            return

        metadata = CycleMetadata(
            cycle_id=cycle_id,
            product=self.pending_load.product,
            batch=self.pending_load.batch,
            notes=self.pending_load.notes,
        )
        started_at = datetime.now()
        cycle = {
            "metadata": metadata.to_dict(),
            "started_at": started_at.isoformat(timespec="seconds"),
            "registrars": self._cycle_registrars(),
            "records": [],
        }
        try:
            self.storage.save_cycle(cycle)
        except OSError as error:
            messagebox.showerror(
                "Створення циклу",
                f"Не вдалося зберегти початкові відомості циклу: {error}",
            )
            return

        self.metadata = metadata
        self.started_at = started_at
        self.finished_at = None
        self.completed_cycle = None
        self.pending_load = None
        self.measurement_active = True
        self.history.clear()
        self.current_record_time = None
        self.load_info_screen.set_cycle_id(cycle_id)
        self.monitor_screen.set_selected_loggers(self.selected_macs)
        self.monitor_screen.set_cycle(self.metadata.to_dict(), self.started_at)
        self.show_screen(self.monitor_screen)
        self._render_monitor()

    def _cycle_registrars(self) -> list[dict]:
        return [
            {
                "mac": mac,
                "label": self.sensor_label(mac),
                "rssi": self.devices.get(mac, LoggerDevice(mac)).rssi,
                "voltage": self.devices.get(mac, LoggerDevice(mac)).voltage,
                **self.logger_placements.get(mac, {}),
            }
            for mac in self.selected_macs
        ]

    def stop_measurement(self) -> None:
        if not self.measurement_active or self.started_at is None or self.metadata is None:
            return
        self.finished_at = datetime.now()
        self.measurement_active = False
        cycle = {
            "metadata": self.metadata.to_dict(),
            "started_at": self.started_at.isoformat(timespec="seconds"),
            "finished_at": self.finished_at.isoformat(timespec="seconds"),
            "registrars": self._cycle_registrars(),
            "records": [
                {"time": record.time.isoformat(timespec="seconds"), "values": record.values.copy()}
                for record in self.history
            ],
        }
        self.completed_cycle = cycle
        try:
            self.storage.save_cycle(cycle)
        except OSError as error:
            messagebox.showwarning("Збереження циклу", f"Не вдалося зберегти цикл автоматично: {error}")
        self.completed_screen.show_summary(self.cycle_summary_values())
        self.show_screen(self.completed_screen)

    def cycle_summary_values(self) -> list[tuple[str, str]]:
        if self.completed_cycle is None:
            return []
        started = datetime.fromisoformat(self.completed_cycle["started_at"])
        finished = datetime.fromisoformat(self.completed_cycle["finished_at"])
        seconds = int((finished - started).total_seconds())
        duration = f"{seconds // 3600:02d}:{(seconds % 3600) // 60:02d}:{seconds % 60:02d}"
        metadata = self.completed_cycle["metadata"]
        values = [
            ("ID циклу", metadata["cycle_id"]),
            ("Препарат", metadata["product"]),
            ("Серія", metadata["batch"]),
            ("Примітки", metadata.get("notes") or "—"),
            ("Дата початку", started.strftime("%d.%m.%Y")),
            ("Час початку", started.strftime("%H:%M:%S")),
            ("Дата завершення", finished.strftime("%d.%m.%Y")),
            ("Час завершення", finished.strftime("%H:%M:%S")),
            ("Тривалість процесу", duration),
            ("Кількість регістраторів", str(len(self.completed_cycle["registrars"]))),
            ("Кількість записів", str(len(self.completed_cycle["records"]))),
        ]
        temperatures = [
            value
            for record in self.completed_cycle["records"]
            for value in record["values"].values()
        ]
        if temperatures:
            values.extend([
                ("Мінімальна температура", f"{min(temperatures):.1f} °C"),
                ("Максимальна температура", f"{max(temperatures):.1f} °C"),
                ("Середня температура", f"{sum(temperatures) / len(temperatures):.1f} °C"),
            ])
        return values

    def export_data(self) -> None:
        if self.completed_cycle is None:
            messagebox.showinfo("Експорт", "Спочатку зупиніть вимірювання.")
            return
        path = filedialog.asksaveasfilename(
            title="Експорт даних датчиків",
            defaultextension=".csv",
            filetypes=[("CSV", "*.csv")],
            initialfile=f"{self.completed_cycle['metadata']['cycle_id']}.csv",
        )
        if not path:
            return
        self.storage.export_csv(self.completed_cycle, path)
        messagebox.showinfo("Експорт", f"Дані збережено у файл:\n{path}")

    def generate_report(self) -> None:
        if self.completed_cycle is None:
            messagebox.showinfo("Звіт", "Спочатку зупиніть вимірювання.")
            return
        self.storage.open_html_report(self.completed_cycle, self.cycle_summary_values())

    def show_graph(self) -> None:
        if self.completed_cycle is None:
            messagebox.showinfo("Графіки", "Спочатку зупиніть вимірювання.")
            return
        show_temperature_graph(self.root, self.completed_cycle)

    def show_settings_placeholder(self) -> None:
        messagebox.showinfo("Налаштування", "Ця функція буде реалізована у наступній версії програми.")

    def show_add_logger_placeholder(self) -> None:
        messagebox.showinfo(
            "Додати регістратор",
            "Функція пошуку та додавання регістраторів буде реалізована у наступній версії.",
        )

    def _process_messages(self) -> None:
        while True:
            try:
                message = self.serial_reader.messages.get_nowait()
            except queue.Empty:
                break
            self._process_message(message)

    def _process_message(self, message: dict) -> None:
        message_type = message.get("type")
        if message_type == "connection":
            self.com_status = "Підключено" if message.get("connected") else "Немає підключення"
            return
        if message_type == "status":
            event = message.get("event")
            if event == "started":
                self.esp32_status = "Запущено"
            elif event == "running":
                self.esp32_status = "Працює"
            return
        if message_type != "advertisement":
            return

        mac = message.get("mac")
        if not mac:
            return
        device_id, temperature, voltage = decode_packet(message.get("manufacturer_data", ""))
        device = self.devices.setdefault(mac, LoggerDevice(mac=mac))
        if device_id is not None:
            device.device_id = device_id
        device.rssi = message.get("rssi")
        device.last_seen = datetime.now()
        device.packets += 1
        if temperature is not None:
            device.temperature = temperature
        if voltage is not None:
            device.voltage = voltage

    def _schedule_update(self) -> None:
        if self.running:
            self.update_after = self.root.after(UI_REFRESH_MS, self._update_interface)

    def _update_interface(self) -> None:
        self.update_after = None
        if not self.running:
            return
        self._process_messages()
        if self.measurement_active:
            self._check_record_interval()
            self._render_monitor()
        self._schedule_update()

    def _check_record_interval(self) -> None:
        if not self.selected_macs:
            return
        now = datetime.now()
        record_time = now.replace(
            second=(now.second // RECORD_INTERVAL_SECONDS) * RECORD_INTERVAL_SECONDS,
            microsecond=0,
        )
        if self.current_record_time is None:
            if not self._all_selected_loggers_ready():
                return
            self.current_record_time = record_time
            self._create_snapshot(record_time)
            return
        if self.current_record_time != record_time:
            self.current_record_time = record_time
            self._create_snapshot(record_time)

    def _all_selected_loggers_ready(self) -> bool:
        return bool(self.selected_macs) and all(
            mac in self.devices and self.devices[mac].temperature is not None
            for mac in self.selected_macs
        )

    def _create_snapshot(self, record_time: datetime) -> None:
        values: dict[str, float] = {}
        for mac in self.selected_macs:
            device = self.devices.get(mac)
            if device is None:
                continue
            temperature = device.temperature
            if temperature is not None:
                values[mac] = temperature
        self.history.append(HistoryRecord(record_time, values))
        while len(self.history) > MAX_HISTORY_RECORDS:
            self.history.pop(0)

    def _render_monitor(self) -> None:
        header_texts = {"date": "Дата", "time": "Час", ADD_COLUMN: "＋ Додати регістратор"}
        for mac in self.selected_macs:
            device = self.devices.get(mac, LoggerDevice(mac))
            rssi = "—" if device.rssi is None else f"RSSI: {device.rssi} dBm"
            voltage = "—" if device.voltage is None else f"Батарея: {device.voltage:.2f} V"
            placement = self.logger_placements.get(mac, {})
            in_product = "У продукті" if placement.get("in_product") else "Не в продукті"
            status = self._logger_status(mac)
            header_texts[mac] = "\n".join([self.sensor_label(mac), rssi, voltage, in_product, status])

        now = datetime.now()
        live_values = [now.strftime("%d.%m.%Y"), now.strftime("%H:%M:%S")]
        for mac in self.selected_macs:
            device = self.devices.get(mac)
            if device is None or device.temperature is None:
                live_values.append("Очікування")
            else:
                live_values.append(f"{device.temperature:.1f} °C")
        live_values.append("")
        self.monitor_screen.render(
            header_texts,
            self.history,
            live_values,
            f"ESP32: {self.esp32_status}    COM: {self.com_status}    Порт: {COM_PORT}",
            (
                f"Регістраторів: {len(self.selected_macs)}    Записів: {len(self.history)}    "
                f"Інтервал запису: {RECORD_INTERVAL_SECONDS} с"
            ),
        )

    def _logger_status(self, mac: str) -> str:
        device = self.devices.get(mac)
        if device is None or device.last_seen is None:
            return "Очікування"
        if (datetime.now() - device.last_seen).total_seconds() > OFFLINE_TIMEOUT_SECONDS:
            return "Не в мережі"
        return "У мережі"

    def sensor_label(self, mac: str) -> str:
        device = self.devices.get(mac)
        if device is not None and device.device_id:
            return device.device_id
        return mac[-8:].upper()

    def close(self) -> None:
        if self.measurement_active:
            title = "Виконується моніторинг"
            prompt = (
                "Зараз триває збір вимірювань. Якщо закрити програму, він буде перерваний, "
                "а незавершений цикл може не зберегтися. Все одно закрити LyoStalker?"
            )
        else:
            title = "Завершення роботи"
            prompt = "Ви дійсно бажаєте закрити LyoStalker?"
        if not messagebox.askyesno(title, prompt, parent=self.root):
            return

        self.running = False
        self.serial_reader.stop()
        for timer in (self.scan_after, self.update_after):
            if timer is not None:
                try:
                    self.root.after_cancel(timer)
                except tk.TclError:
                    pass
        self.root.destroy()

