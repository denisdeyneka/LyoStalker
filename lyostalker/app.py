"""Application coordinator: owns state, service events and screen navigation."""

import queue
import csv
import math
import sqlite3
import tkinter as tk
from datetime import datetime, timedelta
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from uuid import uuid4

from lyostalker.auth import AuthenticatedUser
from lyostalker.config import (
    BAUD_RATE,
    COM_PORT,
    MAX_HISTORY_RECORDS,
    OFFLINE_TIMEOUT_SECONDS,
    PRESSURE_OFFLINE_TIMEOUT_SECONDS,
    RECORD_INTERVAL_SECONDS,
    RECORD_INTERVAL_OPTIONS,
    UI_REFRESH_MS,
)
from lyostalker.models import (
    CycleDraft,
    CycleMetadata,
    CycleSeries,
    CycleSeriesDraft,
    HistoryRecord,
    LoggerDevice,
    PressureDevice,
)
from lyostalker.screens.completed_cycle import CompletedCycleScreen, show_temperature_graph
from lyostalker.services.output_tasks import backup_database
from lyostalker.screens.backups import BackupScreen
from lyostalker.screens.cycle_archive import CycleArchiveScreen
from lyostalker.screens.components import UserBadge
from lyostalker.screens.cycle_review import CycleReviewScreen
from lyostalker.screens.load_info import LoadInfoScreen
from lyostalker.screens.logger_selection import LoggerSelectionScreen
from lyostalker.screens.main_menu import MainMenuScreen
from lyostalker.screens.monitor import MonitorScreen
from lyostalker.screens.measurement_columns import ordered_channels, temperature_text, pressure_text
from lyostalker.screens.welcome import PasswordSetupDialog, WelcomeScreen
from lyostalker.screens.account_management import AccountManagementScreen
from lyostalker.screens.audit_trail import AuditTrailScreen
from lyostalker.services.ble_protocol import decode_packet
from lyostalker.services.cycle_storage import CycleStorage
from lyostalker.services.history_store import HistoryStore, CycleRows
from lyostalker.services.audit_export import write_csv as write_audit_csv, write_pdf as write_audit_pdf
from lyostalker.services.audit_log import AuditAccessError, AuditIntegrityError, AuditLog
from lyostalker.services.serial_reader import SerialReader
from lyostalker.services.technical_log import TechnicalLog
from lyostalker.services.user_accounts import AccountError, AccountView, UserAccountService
from lyostalker.ui_theme import apply as apply_ui_theme


class LyoStalkerApp:
    def __init__(self, root: tk.Tk, project_dir: Path) -> None:
        self.root = root
        self.project_dir = project_dir
        apply_ui_theme()
        self.storage_settings = project_dir / "storage_location.json"
        self.connection_settings = project_dir / "connection_settings.json"
        self.interval_settings = project_dir / "logging_settings.json"
        self.output_settings = project_dir / "output_settings.json"
        import json
        self.output_paths = {"reports": str(project_dir / "reports"),
                             "exports": str(project_dir / "exports"),
                             "backups": str(project_dir / "backups")}
        if self.output_settings.exists():
            self.output_paths.update(json.loads(self.output_settings.read_text(encoding="utf-8")))
        self._last_backup_day = None
        self._archive_outputs = {}
        self.record_interval = RECORD_INTERVAL_SECONDS
        if self.interval_settings.exists():
            saved_interval = json.loads(self.interval_settings.read_text(encoding="utf-8")).get("seconds")
            if saved_interval in RECORD_INTERVAL_OPTIONS.values():
                self.record_interval = saved_interval
        self.cycle_record_interval = self.record_interval
        self.com_port = COM_PORT
        if self.connection_settings.exists():
            self.com_port = json.loads(self.connection_settings.read_text(encoding="utf-8")).get("port", COM_PORT)
        directory = project_dir / "data"
        if self.storage_settings.exists():
            import json
            directory = Path(json.loads(self.storage_settings.read_text(encoding="utf-8"))["directory"])
        self.storage = HistoryStore(directory)
        self.export_service = CycleStorage(project_dir)
        for path in (project_dir / "cycles").glob("cycle_*.json"):
            self.storage.import_json(path)
        self.account_service = UserAccountService(project_dir)
        self.technical_log = TechnicalLog(project_dir)
        self.audit_log = AuditLog(project_dir)
        self.startup_audit_error: str | None = None
        try:
            self.audit_session_id: str | None = self.audit_log.start_session()
            self.technical_log.info(f"Application session started: {self.audit_session_id}")
        except AuditIntegrityError as error:
            self.audit_session_id = None
            self.startup_audit_error = str(error)
            self.technical_log.error("Audit journal integrity failure at startup", error)
        self.serial_reader = SerialReader(self.com_port, BAUD_RATE, self.technical_log)

        self.devices: dict[str, LoggerDevice] = {}
        self.pressure_devices: dict[str, PressureDevice] = {}
        self.history: list[HistoryRecord] = []
        self.selected_macs: list[str] = []
        self.selected_pressure_ids: list[str] = []
        self.logger_placements: dict[str, dict] = {}
        self.pending_load: CycleDraft | None = None
        self.draft_cycle_id: str | None = None
        self.metadata: CycleMetadata | None = None
        self.series_records: list[dict[str, str | int]] = []
        self.completed_cycle: dict | None = None
        self.started_at: datetime | None = None
        self.finished_at: datetime | None = None
        self.current_record_time: datetime | None = None
        self.measurement_active = False
        self.esp32_status = "Запуск"
        self.com_status = "Відключено"
        self.scan_after: str | None = None
        self.logger_search_active = False
        self.current_screen: tk.Misc | None = None
        self.update_after: str | None = None
        self.running = True
        self.authenticated_user: AuthenticatedUser | None = None
        self.recovery_cycle_available = bool(self.storage.active_cycles())
        self._logger_states: dict[str, str] = {}
        self._pressure_states: dict[str, str] = {}
        self.pressure_discovery_hint = "Очікується відповідь PCG-750 через RS-232."
        self._interval_temperature_values: dict[str, float] = {}
        self._interval_pressure_values: dict[str, float] = {}
        self._next_record_at: datetime | None = None

        self._configure_root()
        self.welcome_screen = WelcomeScreen(root, self.login, self.account_service.login_options())
        self.main_menu_screen = MainMenuScreen(
            root,
            on_monitoring=self.prepare_new_cycle,
            on_vacuum_test=self.open_vacuum_test,
            on_cycle_archive=self.open_cycle_archive,
            on_settings=self.open_settings,
            on_audit_trail=self.open_audit_trail,
            on_account_management=self.open_account_management,
            on_continue_monitoring=self.return_to_monitoring,
            on_logout=self.logout,
            on_backups=self.open_backups,
        )
        self.load_info_screen = LoadInfoScreen(
            root,
            self.cancel_load_preparation,
            self.continue_to_scan,
        )
        self.logger_screen = LoggerSelectionScreen(
            root, self.show_load_info, self.start_scan, self.confirm_selection
        )
        self.cycle_review_screen = CycleReviewScreen(
            root, self.return_to_logger_selection, self.start_measurement
        )
        self.monitor_screen = MonitorScreen(
            root,
            project_dir,
            self.stop_measurement,
            self.generate_interim_report,
            self.export_interim_data,
            self.show_settings_placeholder,
            self.show_add_logger_placeholder,
            self.show_main_menu,
        )
        self.completed_screen = CompletedCycleScreen(
            root,
            self.view_saved_report,
            self.view_saved_data,
            self.prepare_new_cycle,
            self.show_graph,
            self.show_main_menu,
        )
        self.archive_screen = CycleArchiveScreen(root, self.storage, self.show_main_menu,
                                                self.export_archive_cycle, self.report_archive_cycle)
        self.account_screen = AccountManagementScreen(
            root,
            on_back=self.show_main_menu,
            on_create=self.create_account_form,
            on_edit=self.edit_account_form,
            on_toggle=self.toggle_account,
            on_reset=self.reset_account_password,
        )
        self.audit_screen = AuditTrailScreen(
            root,
            on_back=self.show_main_menu,
            on_load=self.load_audit_page,
            on_export=self.export_audit_trail,
        )
        from lyostalker.screens.settings import SettingsScreen
        self.settings_screen = SettingsScreen(root, self.show_main_menu, self.save_settings)
        self.backup_screen = BackupScreen(root, self.show_main_menu, self.create_manual_backup)

        self.screens = [
            self.welcome_screen,
            self.main_menu_screen,
            self.load_info_screen,
            self.logger_screen,
            self.cycle_review_screen,
            self.monitor_screen,
            self.completed_screen,
            self.archive_screen,
            self.account_screen,
            self.audit_screen,
            self.settings_screen,
            self.backup_screen,
        ]
        for screen in self.screens:
            screen.place(x=0, y=0, relwidth=1, relheight=1)
        self.user_badge = UserBadge(root)
        self.user_badge.place_forget()

        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.show_welcome()
        if self.startup_audit_error:
            self.root.after(100, lambda: messagebox.showwarning(
                "Аудиторський слід",
                f"Виявлено порушення цілісності журналу. Перегляд для ADMIN доступний, зміни даних призупинені.\n\n{self.startup_audit_error}",
                parent=self.root,
            ))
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
        if self.current_screen is self.logger_screen and screen is not self.logger_screen:
            self.stop_logger_search()
        self.current_screen = screen
        screen.tkraise()
        if self.authenticated_user is None or screen is self.welcome_screen:
            self.user_badge.place_forget()
            return
        self.user_badge.set_user(self.authenticated_user)
        self.user_badge.place(relx=1.0, x=-16, y=6, anchor="ne")
        self.user_badge.tkraise()

    def show_welcome(self) -> None:
        self.welcome_screen.set_users(self.account_service.login_options())
        self.show_screen(self.welcome_screen)

    def show_main_menu(self) -> None:
        self.main_menu_screen.set_recovery_available(self.recovery_cycle_available)
        self._refresh_menu_live()
        self.show_screen(self.main_menu_screen)

    def return_to_monitoring(self) -> None:
        if self.measurement_active:
            self.show_screen(self.monitor_screen)
            self._render_monitor()
        else:
            self.continue_monitoring()

    def _refresh_menu_live(self) -> None:
        if not self.measurement_active or self.metadata is None:
            self.main_menu_screen.set_live_summary(None)
            return
        macs, headers = ordered_channels(self.selected_macs, self.selected_pressure_ids, self.logger_placements, self.sensor_label)
        now = datetime.now()
        values = [now.strftime("%d.%m.%Y"), now.strftime("%H:%M:%S")]
        for mac in macs:
            device = self.devices.get(mac)
            value = device.temperature if device and self._logger_status(mac) == "У мережі" else None
            values.append(temperature_text(value))
        for serial in self.selected_pressure_ids:
            device = self.pressure_devices.get(serial)
            value = device.pressure_mbar if device and self._pressure_status(serial) == "У мережі" else None
            values.append(pressure_text(value))
        self.main_menu_screen.set_live_summary(f"Активний цикл {self.metadata.cycle_id}", headers, values)

    def logout(self) -> None:
        if self.authenticated_user is not None:
            self._record_event(
                category="AUTH",
                event_type="logout_succeeded",
                description="Користувач вийшов із системи.",
                object_type="user_account",
                object_id=self.authenticated_user.user_id,
            )
        self.authenticated_user = None
        self.welcome_screen.clear_password()
        self.show_welcome()

    def login(self) -> None:
        user_id, password = self.welcome_screen.get_credentials()
        attempt = self.account_service.attempt_login(user_id, password)
        self.welcome_screen.clear_password()
        account_label = self.account_service.account_label(user_id) if user_id else None
        if attempt.status in {"invalid", "locked_now"}:
            self._record_event(
                category="AUTH", event_type="login_failed",
                description="Невдала спроба входу.", object_type="user_account",
                object_id=user_id or None, outcome="FAILURE",
                details={"failed_attempts_in_window": attempt.failed_count},
                attempted_account=account_label,
            )
        if attempt.status == "account_blocked":
            self._record_event(
                category="AUTH", event_type="blocked_account_login_attempt",
                description="Спроба входу під заблокованим обліковим записом.",
                object_type="user_account", object_id=user_id, outcome="FAILURE",
                attempted_account=account_label,
            )
            messagebox.showerror("Авторизація", "Обліковий запис заблоковано.")
            return
        if attempt.status in {"locked", "locked_now"}:
            event_type = "login_attempt_during_lock" if attempt.status == "locked" else "login_temporarily_locked"
            self._record_event(
                category="SECURITY", event_type=event_type,
                description=("Спробу входу відхилено через тимчасове блокування." if attempt.status == "locked" else "Вхід тимчасово заблоковано після п’яти невдалих спроб."),
                object_type="user_account", object_id=user_id or None, outcome="FAILURE" if attempt.status == "locked" else "WARNING",
                details={"failed_attempts": attempt.failed_count, "locked_until_utc": attempt.locked_until},
                attempted_account=account_label,
            )
            messagebox.showerror("Авторизація", "Забагато невдалих спроб. Спробуйте через 60 секунд.")
            return
        user = attempt.user
        if user is None:
            messagebox.showerror("Авторизація", "Невірне ім’я або пароль.")
            return
        if attempt.status == "password_setup" or self.account_service.needs_password(user.user_id):
            self._record_event(
                category="AUTH", event_type="first_login_password_setup_started",
                description="Користувач розпочав первинне налаштування пароля.",
                object_type="user_account", object_id=user.user_id, outcome="NEEDS_SETUP",
                attempted_account=user.display_name, system_actor=True,
            )
            PasswordSetupDialog(self.root, user, lambda new, confirm: self.set_first_password(user, new, confirm))
            return
        self._complete_login(user)

    def set_first_password(self, user: AuthenticatedUser, password: str, confirmation: str) -> bool:
        if not self._ensure_journal_healthy():
            return False
        try:
            self.account_service.set_initial_password(user.user_id, password, confirmation)
        except (AccountError, OSError) as error:
            technical_ref = self.technical_log.error("Initial password setup failed", error) if isinstance(error, OSError) else None
            self._record_event(
                category="SECURITY", event_type="password_setup_failed",
                description="Не вдалося встановити пароль під час першого входу.",
                object_type="user_account", object_id=user.user_id, outcome="FAILURE",
                details={"reason": str(error), "technical_ref": technical_ref},
                attempted_account=user.display_name, system_actor=True,
            )
            messagebox.showerror("Створення пароля", str(error))
            return False
        self._record_event(
            category="SECURITY", event_type="initial_password_set",
            description="Користувач установив пароль під час першого входу.",
            object_type="user_account", object_id=user.user_id,
            attempted_account=user.display_name, system_actor=True,
        )
        self._complete_login(user, show_menu_after_password_setup=True)
        return True

    def _complete_login(self, user: AuthenticatedUser, *, show_menu_after_password_setup: bool = False) -> None:
        self.authenticated_user = user
        self._record_event(
            category="AUTH", event_type="login_succeeded",
            description="Успішний вхід користувача.",
            object_type="user_account", object_id=user.user_id, actor=user,
        )
        if self.measurement_active:
            self.show_main_menu()
        elif self.recovery_cycle_available and user.role in {"ADMIN", "OPERATOR"}:
            self.continue_monitoring()
        elif user.role == "ADMIN" or show_menu_after_password_setup:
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
        self.archive_screen.refresh()
        self.show_screen(self.archive_screen)

    def _archive_cycle(self, cycle_id: str) -> dict:
        cycle = self.storage.details(cycle_id)
        cycle["records"] = CycleRows(self.storage, cycle_id)
        if not cycle.get("finished_at"):
            cycle["snapshot_at"] = datetime.now().isoformat(timespec="seconds")
        return cycle

    def export_archive_cycle(self, cycle_id: str, kind: str) -> None:
        if not self._ensure_journal_healthy():
            return
        path = filedialog.asksaveasfilename(parent=self.root, defaultextension=".csv",
                                           filetypes=[("CSV", "*.csv")], initialfile=f"{cycle_id}.csv")
        if not path:
            return
        try:
            self.export_service.export_csv(self._archive_cycle(cycle_id), path)
        except (OSError, ValueError, sqlite3.Error, csv.Error) as error:
            self._record_event(category="EXPORT", event_type="cycle_data_export_failed",
                               description="Не вдалося експортувати цикл.", object_type="cycle",
                               object_id=cycle_id, outcome="FAILURE")
            messagebox.showerror("Експорт", str(error), parent=self.root)
            return
        self._record_event(category="EXPORT", event_type="cycle_data_export_succeeded",
                           description="Експортовано дані з архіву.", object_type="cycle",
                           object_id=cycle_id, details={"format": "CSV", "file_name": Path(path).name})
        messagebox.showinfo("Експорт", f"Збережено: {path}", parent=self.root)

    def report_archive_cycle(self, cycle_id: str) -> None:
        if not self._ensure_journal_healthy():
            return
        try:
            cycle = self._archive_cycle(cycle_id)
            self.export_service.open_html_report(cycle, self.cycle_summary_values(cycle))
        except (OSError, ValueError, sqlite3.Error) as error:
            self._record_event(category="REPORT", event_type="cycle_report_failed",
                               description="Не вдалося сформувати звіт архівного циклу.",
                               object_type="cycle", object_id=cycle_id, outcome="FAILURE")
            messagebox.showerror("Звіт", str(error), parent=self.root)
            return
        self._record_event(category="REPORT", event_type="cycle_report_succeeded",
                           description="Сформовано звіт архівного циклу.", object_type="cycle", object_id=cycle_id)

    def open_backups(self) -> None:
        if not self._is_admin():
            return
        self.show_screen(self.backup_screen)
        self._refresh_backup_status()

    def _refresh_backup_status(self) -> None:
        folder = Path(self.output_paths["backups"])
        try:
            files = sorted(folder.glob("history_*.sqlite3"), key=lambda p: p.stat().st_mtime, reverse=True)
            if not files:
                self.backup_screen.update_status({}, "Резервних копій ще немає.")
                return
            latest = files[0]
            stat = latest.stat()
            self.backup_screen.update_status({
                "date": datetime.fromtimestamp(stat.st_mtime).strftime("%d.%m.%Y %H:%M:%S"),
                "path": str(latest), "size": f"{stat.st_size / 1048576:.2f} MB",
                "status": "Створена з перевіркою" if latest == getattr(self, "_verified_backup", None)
                          else "Файл знайдено · повторна перевірка не виконана",
            })
        except OSError as error:
            self.backup_screen.update_status({}, str(error))

    def create_manual_backup(self) -> None:
        import threading
        if not self._is_admin() or getattr(self, "_backup_busy", False):
            return
        self._backup_busy = True
        self.backup_screen.update_status({}, "Створення резервної копії…", busy=True)
        source = self.storage.directory / "history.sqlite3"
        destination = Path(self.output_paths["backups"])
        def run():
            try:
                result, error = backup_database(source, destination), None
            except (OSError, sqlite3.Error) as exc:
                result, error = None, str(exc)
            self.root.after(0, lambda: self._finish_manual_backup(result, error))
        threading.Thread(target=run, daemon=True).start()

    def _finish_manual_backup(self, result, error) -> None:
        self._backup_busy = False
        if result:
            self._verified_backup = result
        self._refresh_backup_status()
        self.backup_screen.create.configure(state="normal")
        self.backup_screen.message.configure(text=f"Помилка: {error}" if error else "Резервну копію створено.")

    def open_settings(self) -> None:
        if not self._is_admin():
            return
        self.settings_screen.load(self.storage.directory, self.com_port, self.record_interval,
                                  self.output_paths, f"ESP32: {self.esp32_status} · COM: {self.com_status}")
        self.show_screen(self.settings_screen)

    def save_settings(self, directory: str, port: str, interval_label: str, outputs: dict[str, str]) -> None:
        import json
        import os
        if not self._is_admin():
            return
        if not port:
            self.settings_screen.error.configure(text="Оберіть COM-порт.")
            return
        if interval_label not in RECORD_INTERVAL_OPTIONS:
            self.settings_screen.error.configure(text="Оберіть інтервал запису.")
            return
        if self.measurement_active or self.storage.active_cycles():
            self.settings_screen.error.configure(text="Зміни доступні після завершення активного циклу.")
            return
        try:
            if set(outputs) != set(self.output_paths) or any(not p for p in outputs.values()):
                raise ValueError("Вкажіть усі папки збереження.")
            for value in outputs.values():
                folder = Path(value)
                folder.mkdir(parents=True, exist_ok=True)
                import tempfile
                with tempfile.TemporaryFile(dir=folder):
                    pass
            if Path(directory).resolve() != self.storage.directory.resolve():
                self.move_storage(Path(directory))
            if port != self.com_port:
                temp = self.connection_settings.with_suffix(".tmp")
                temp.write_text(json.dumps({"port": port}), encoding="utf-8")
                os.replace(temp, self.connection_settings)
                self.serial_reader.stop()
                self.com_port = port
                self.serial_reader = SerialReader(port, BAUD_RATE, self.technical_log)
                self.com_status = "Відключено"
            seconds = RECORD_INTERVAL_OPTIONS[interval_label]
            temp = self.interval_settings.with_suffix(".tmp")
            temp.write_text(json.dumps({"seconds": seconds}), encoding="utf-8")
            os.replace(temp, self.interval_settings)
            self.record_interval = seconds
            temp = self.output_settings.with_suffix(".tmp")
            temp.write_text(json.dumps(outputs, ensure_ascii=False), encoding="utf-8")
            os.replace(temp, self.output_settings)
            self.output_paths = outputs
            self.show_main_menu()
        except (OSError, RuntimeError, ValueError, sqlite3.Error) as error:
            self.settings_screen.error.configure(text=str(error))

    def move_storage(self, directory: Path) -> None:
        import json
        if not self._is_admin() or self.measurement_active or self.storage.active_cycles():
            raise PermissionError("Перенесення доступне ADMIN за відсутності активного циклу.")
        old = self.storage.directory.resolve()
        directory = directory.resolve()
        if directory == old:
            return
        target = directory / "history.sqlite3"
        if target.exists():
            raise FileExistsError("У папці вже є база history.sqlite3.")
        import shutil
        directory.mkdir(parents=True, exist_ok=True)
        if shutil.disk_usage(directory).free < (old / "history.sqlite3").stat().st_size * 2 + 1048576:
            raise OSError("Недостатньо вільного місця.")
        candidate = HistoryStore(directory)
        try:
            self.storage.db.backup(candidate.db)
            if candidate.db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise OSError("Помилка перевірки бази.")
            for table in ("cycles", "samples", "gaps"):
                query = f"SELECT count(*) FROM {table}"
                if self.storage.db.execute(query).fetchone() != candidate.db.execute(query).fetchone():
                    raise OSError("Неповне перенесення.")
            import os
            temp = self.storage_settings.with_suffix(".tmp")
            temp.write_text(json.dumps({"directory": str(directory)}), encoding="utf-8")
            os.replace(temp, self.storage_settings)
        except Exception:
            candidate.close()
            raise
        self.storage.close()
        self.storage = candidate

    def open_audit_trail(self) -> None:
        if not self._is_admin():
            return
        try:
            actor = self._current_user()
            options = self.audit_log.filter_options(actor)
            self.audit_screen.set_filter_options(options, self.account_service.list_accounts())
        except (AuditAccessError, OSError, sqlite3.Error) as error:
            self.technical_log.exception("Failed to initialize audit screen")
            self.show_screen(self.audit_screen)
            self.audit_screen.show_error(f"Не вдалося відкрити аудиторський слід: {error}")
            return
        filters = self.audit_screen.collect_filters()
        self.audit_screen.filters = filters
        self.audit_screen.offset = 0
        self.show_screen(self.audit_screen)
        self.load_audit_page(filters, 0)

    def load_audit_page(self, filters: dict[str, str], offset: int) -> None:
        if not self._is_admin():
            self.show_main_menu()
            return
        try:
            actor = self._current_user()
            integrity_ok, integrity_message = self.audit_log.verify_integrity(actor)
            events, total = self.audit_log.query(actor, filters, offset=offset)
            self.audit_screen.show_events(events, total, integrity_ok, integrity_message)
        except (AuditAccessError, AuditIntegrityError, OSError, sqlite3.Error, ValueError) as error:
            self.technical_log.exception("Failed to load audit events")
            self.audit_screen.show_error(f"Не вдалося завантажити аудиторський слід: {error}")

    def export_audit_trail(self, file_format: str, filters: dict[str, str]) -> None:
        if not self._is_admin():
            return
        if file_format not in {"csv", "pdf"}:
            return
        actor = self._current_user()
        events: list[dict] = []
        try:
            integrity_ok, integrity_message = self.audit_log.verify_integrity(actor)
            if not integrity_ok:
                messagebox.showerror("Експорт аудиту", f"Експорт заблоковано через помилку цілісності: {integrity_message}")
                return
            events, _ = self.audit_log.query(actor, filters, limit=None)
            readable_filters = self._readable_audit_filters(filters)
            filter_text = "\n".join(f"{key}: {value}" for key, value in readable_filters.items()) or "Без фільтрів"
            if not messagebox.askyesno(
                "Підтвердження експорту",
                f"Буде включено {len(events)} подій із такими фільтрами:\n\n{filter_text}\n\nПродовжити?",
            ):
                return
            extension = file_format
            path = filedialog.asksaveasfilename(
                title="Експорт аудиторського сліду",
                defaultextension=f".{extension}",
                filetypes=[("CSV", "*.csv")] if file_format == "csv" else [("PDF", "*.pdf")],
                initialfile=f"audit_trace.{extension}",
            )
            if not path:
                return
            if file_format == "csv":
                write_audit_csv(events, path)
            else:
                write_audit_pdf(events, path, readable_filters)
        except Exception as error:
            technical_ref = self.technical_log.error("Audit export failed", error)
            try:
                self._record_event(
                    category="EXPORT", event_type="audit_export_failed",
                    description=f"Не вдалося експортувати аудиторський слід у {file_format.upper()}.",
                    object_type="audit_trail", outcome="FAILURE",
                    details={"format": file_format.upper(), "filters": filters, "technical_ref": technical_ref},
                    actor=actor,
                )
            except Exception:
                pass
            messagebox.showerror("Експорт аудиту", f"Експорт не виконано: {error}")
            return
        self._record_event(
            category="EXPORT", event_type="audit_export_succeeded",
            description=f"Експортовано аудиторський слід у форматі {file_format.upper()}.",
            object_type="audit_trail", outcome="SUCCESS",
            details={"format": file_format.upper(), "filters": filters, "event_count": len(events), "file_name": Path(path).name},
            actor=actor,
        )
        self.load_audit_page(filters, self.audit_screen.offset)
        messagebox.showinfo("Експорт аудиту", f"Експортовано подій: {len(events)}")

    def _readable_audit_filters(self, filters: dict[str, str]) -> dict[str, str]:
        labels = {account.user_id: account.display_name for account in self.account_service.list_accounts()}
        result: dict[str, str] = {}
        names = {
            "start_date": "Від дати",
            "end_date": "До дати",
            "user_id": "Користувач",
            "category": "Категорія",
            "outcome": "Результат",
            "query": "Пошук в описі",
            "cycle_id": "ID циклу",
            "series": "Серія",
        }
        for key, value in filters.items():
            if not value:
                continue
            display = "SYSTEM" if key == "user_id" and value == "__SYSTEM__" else labels.get(value, value) if key == "user_id" else value
            result[names.get(key, key)] = display
        return result

    def open_account_management(self) -> None:
        if self.authenticated_user is None or self.authenticated_user.role != "ADMIN":
            messagebox.showerror("Доступ заборонено", "Керування обліковими записами доступне лише ADMIN.")
            return
        if not self._ensure_journal_healthy():
            return
        self.account_screen.refresh(self.account_service.list_accounts(), self.authenticated_user.user_id)
        self.show_screen(self.account_screen)

    def create_account_form(self) -> None:
        if not self._is_admin() or not self._ensure_journal_healthy():
            return
        self.account_screen.show_editor(None, self._create_account)

    def _create_account(self, first_name: str, last_name: str, role: str) -> bool:
        try:
            account = self.account_service.create_account(first_name, last_name, role, self._current_user())
        except (AccountError, OSError) as error:
            self._record_account_failure("account_create_failed", None, f"{first_name} {last_name}".strip(), error, {"attempted_role": role})
            self.account_screen.show_notice(str(error), is_error=True)
            return False
        self._record_account_audit("account_created", account, {"new": {"first_name": account.first_name, "last_name": account.last_name, "role": account.role, "active": account.active}})
        self._refresh_account_views()
        self.account_screen.show_notice("Обліковий запис створено.")
        return True

    def edit_account_form(self, account: AccountView) -> None:
        if not self._is_admin() or not self._ensure_journal_healthy():
            return
        self.account_screen.show_editor(account, lambda first, last, role: self._update_account(account, first, last, role))

    def _update_account(self, account: AccountView, first_name: str, last_name: str, role: str) -> bool:
        try:
            updated = self.account_service.update_account(account.user_id, first_name, last_name, role, self._current_user())
        except (AccountError, OSError) as error:
            self._record_account_failure("account_update_failed", account.user_id, account.display_name, error, {
                "old": {"first_name": account.first_name, "last_name": account.last_name, "role": account.role},
                "attempted_new": {"first_name": first_name, "last_name": last_name, "role": role},
            })
            self.account_screen.show_notice(str(error), is_error=True)
            return False
        if account.display_name != updated.display_name:
            self._record_account_audit("account_name_changed", updated, {
                "old": {"first_name": account.first_name, "last_name": account.last_name},
                "new": {"first_name": updated.first_name, "last_name": updated.last_name},
            })
        if account.role != updated.role:
            self._record_account_audit("account_role_changed", updated, {"old": {"role": account.role}, "new": {"role": updated.role}})
        self._refresh_account_views()
        self.account_screen.show_notice("Дані облікового запису збережено.")
        return True

    def toggle_account(self, account: AccountView) -> None:
        if not self._is_admin() or not self._ensure_journal_healthy():
            return
        active = not account.active
        action = "АКТИВУВАТИ" if active else "ЗАБЛОКУВАТИ"
        verb = "повторно активувати" if active else "заблокувати"
        self.account_screen.show_confirmation(
            f"Підтвердити дію: {verb} обліковий запис {account.display_name}?",
            action,
            lambda: self._apply_account_status(account, active),
        )

    def _apply_account_status(self, account: AccountView, active: bool) -> None:
        try:
            updated = self.account_service.set_active(account.user_id, active, self._current_user())
        except (AccountError, OSError) as error:
            self._record_account_failure("account_status_change_failed", account.user_id, account.display_name, error, {"old_active": account.active, "attempted_active": active})
            self.account_screen.show_notice(str(error), is_error=True)
        else:
            self._record_account_audit(
                "account_reactivated" if active else "account_blocked", updated,
                {"old": {"active": account.active}, "new": {"active": updated.active}},
            )
            self.account_screen.show_notice("Обліковий запис активовано." if active else "Обліковий запис заблоковано.")
        self._refresh_account_views()

    def reset_account_password(self, account: AccountView) -> None:
        if not self._is_admin() or not self._ensure_journal_healthy():
            return
        self.account_screen.show_confirmation(
            f"Скинути пароль для {account.display_name}? Під час наступного входу користувач створить новий пароль.",
            "СКИНУТИ ПАРОЛЬ",
            lambda: self._apply_password_reset(account),
        )

    def _apply_password_reset(self, account: AccountView) -> None:
        try:
            self.account_service.reset_password(account.user_id, self._current_user())
        except (AccountError, OSError) as error:
            self._record_account_failure("password_reset_failed", account.user_id, account.display_name, error)
            self.account_screen.show_notice(str(error), is_error=True)
        else:
            self._record_account_audit("password_reset", account, {"new": {"needs_password_setup": True}})
            self.account_screen.show_notice(f"Пароль для {account.display_name} скинуто. Потрібно створити новий під час наступного входу.")
        self._refresh_account_views()

    def _record_account_audit(self, action: str, account: AccountView, details: dict | None = None) -> None:
        descriptions = {
            "account_created": "Створено обліковий запис.",
            "account_name_changed": "Змінено ім’я або прізвище користувача.",
            "account_role_changed": "Змінено роль користувача.",
            "account_blocked": "Обліковий запис заблоковано.",
            "account_reactivated": "Обліковий запис повторно активовано.",
            "password_reset": "Скинуто пароль; потрібне первинне налаштування.",
        }
        try:
            self._record_event(
                category="USER_ACCOUNT", event_type=action,
                description=descriptions.get(action, action), object_type="user_account",
                object_id=account.user_id, details={"target_name": account.display_name, **(details or {})},
                actor=self._current_user(),
            )
        except (OSError, AuditIntegrityError, AccountError) as error:
            self.account_screen.show_notice(
                f"Облікову дію збережено, але не вдалося додати запис до журналу: {error}", is_error=True
            )

    def _record_account_failure(
        self, action: str, user_id: str | None, user_name: str, error: Exception, details: dict | None = None
    ) -> None:
        technical_ref = self.technical_log.error(f"Account operation failed: {action}", error) if isinstance(error, OSError) else None
        self._record_event(
            category="USER_ACCOUNT", event_type=action,
            description="Адміністративну дію з обліковим записом не виконано.",
            object_type="user_account", object_id=user_id, outcome="FAILURE",
            details={"target_name": user_name, "reason": str(error), "technical_ref": technical_ref, **(details or {})},
            actor=self.authenticated_user,
        )

    def _record_event(
        self,
        *,
        category: str,
        event_type: str,
        description: str,
        object_type: str = "",
        object_id: str | None = None,
        outcome: str = "SUCCESS",
        details: dict | None = None,
        actor: AuthenticatedUser | None = None,
        attempted_account: str | None = None,
        system_actor: bool = False,
        strict: bool = False,
    ) -> dict:
        try:
            return self.audit_log.record(
                None if system_actor else (actor if actor is not None else self.authenticated_user),
                category=category,
                event_type=event_type,
                description=description,
                object_type=object_type,
                object_id=object_id,
                outcome=outcome,
                details=details,
                attempted_account=attempted_account,
            )
        except (OSError, AuditIntegrityError, sqlite3.Error) as error:
            technical_ref = self.technical_log.error(f"Audit event write failed: {event_type}", error)
            if strict:
                raise
            messagebox.showwarning("Аудиторський слід", f"Подію не вдалося зберегти. Код технічного журналу: {technical_ref}")
            return {}

    def _refresh_account_views(self) -> None:
        current_id = self.authenticated_user.user_id if self.authenticated_user else ""
        self.account_screen.refresh(self.account_service.list_accounts(), current_id)
        self.welcome_screen.set_users(self.account_service.login_options())

    def _is_admin(self) -> bool:
        if self.authenticated_user is None or self.authenticated_user.role != "ADMIN":
            messagebox.showerror("Доступ заборонено", "Ця дія доступна лише ADMIN.")
            return False
        return True

    def _current_user(self) -> AuthenticatedUser:
        if not self._is_admin() or self.authenticated_user is None:
            raise AccountError("Потрібно увійти під обліковим записом ADMIN.")
        return self.authenticated_user

    def _ensure_journal_healthy(self) -> bool:
        healthy, reason = self.audit_log.check_integrity()
        if not healthy:
            messagebox.showerror(
                "Аудиторський слід",
                f"Операцію призупинено через помилку цілісності журналу:\n{reason}",
                parent=self.root,
            )
            return False
        return True

    def continue_monitoring(self) -> None:
        if self.measurement_active:
            self.return_to_monitoring()
            return
        active = self.storage.active_cycles()
        if not active:
            return
        data = self.storage.details(active[0])
        self.cycle_record_interval = data.get("record_interval_seconds", RECORD_INTERVAL_SECONDS)
        meta = data["metadata"]
        self.metadata = CycleMetadata(**{k: meta[k] for k in CycleMetadata.__dataclass_fields__ if k in meta})
        self.started_at = datetime.fromisoformat(data["started_at"])
        self.series_records = data.get("series", [])
        self.selected_macs = [r["mac"] for r in data.get("registrars", [])]
        self.logger_placements = {r["mac"]: r for r in data.get("registrars", [])}
        self.selected_pressure_ids = [r["serial_number"] for r in data.get("pressure_sensors", [])]
        self.history.clear()
        self._interval_temperature_values.clear()
        self._interval_pressure_values.clear()
        now = datetime.now()
        self.storage.resume(active[0], now.isoformat(timespec="seconds"))
        self._next_record_at = now + timedelta(seconds=self.cycle_record_interval)
        self.measurement_active = True
        self.serial_reader.start()
        self.monitor_screen.set_selected_loggers(self.selected_macs, self.selected_pressure_ids)
        self.monitor_screen.set_cycle(meta, self.started_at, self.series_records)
        self.show_screen(self.monitor_screen)

    def show_load_info(self) -> None:
        self.show_screen(self.load_info_screen)

    def prepare_new_cycle(self) -> None:
        if self.measurement_active:
            self.return_to_monitoring()
            return
        if self.storage.active_cycles():
            messagebox.showwarning("Цикл", "Спочатку продовжіть незавершений цикл.")
            self.show_main_menu()
            return
        self.pending_load = None
        self.load_info_screen.clear_validation_error()
        try:
            self.draft_cycle_id = self.storage.allocate_cycle_id()
        except sqlite3.Error as error:
            messagebox.showerror("ID циклу", str(error))
            return
        self.load_info_screen.set_cycle_id(self.draft_cycle_id)
        self.show_load_info()

    def cancel_load_preparation(self) -> None:
        self.pending_load = None
        self.draft_cycle_id = None
        self.load_info_screen.clear_validation_error()
        self.show_main_menu()

    def continue_to_scan(self) -> None:
        self.pending_load = None
        values = self.load_info_screen.get_values()
        errors: list[str] = []
        if not values["product"].strip():
            errors.append("Вкажіть препарат.")

        series_drafts: list[CycleSeriesDraft] = []
        missing_series_data = False
        invalid_quantity = False
        focus_target: tuple[int, int] | None = None
        for index, row in enumerate(values["series"]):
            batch = row["batch"]
            quantity_text = row["quantity"].strip()
            if not batch.strip() or not quantity_text:
                missing_series_data = True
                if focus_target is None:
                    focus_target = (index, 0 if not batch.strip() else 1)
                continue
            if not quantity_text.isascii() or not quantity_text.isdigit():
                invalid_quantity = True
                if focus_target is None:
                    focus_target = (index, 1)
                continue
            try:
                quantity = int(quantity_text)
            except ValueError:
                invalid_quantity = True
                if focus_target is None:
                    focus_target = (index, 1)
                continue
            if quantity <= 0:
                invalid_quantity = True
                if focus_target is None:
                    focus_target = (index, 1)
                continue
            series_drafts.append(CycleSeriesDraft(batch=batch, quantity=quantity))

        if missing_series_data:
            errors.append("Для кожного рядка вкажіть серію та кількість.")
        if invalid_quantity:
            errors.append("Кількість має бути цілим числом більше нуля.")
        if errors:
            self.load_info_screen.show_validation_error(" ".join(errors))
            if not values["product"].strip():
                self.load_info_screen.entries["product"].focus_set()
            elif focus_target is not None:
                self.load_info_screen.series_entries[focus_target[0]][focus_target[1]].focus_set()
            return
        self.load_info_screen.clear_validation_error()
        self.pending_load = CycleDraft(
            product=values["product"],
            series=series_drafts,
            notes=values["notes"],
        )
        self.start_scan(reset_configuration=True)

    def start_scan(self, reset_configuration: bool = False) -> None:
        if self.scan_after is not None:
            try:
                self.root.after_cancel(self.scan_after)
            except tk.TclError:
                pass
            self.scan_after = None
        if reset_configuration:
            self.devices.clear()
            self._logger_states.clear()
            self.selected_macs.clear()
            self.selected_pressure_ids.clear()
            self.logger_placements.clear()
            self.logger_screen.reset_configuration()
        self.logger_screen.clear_validation_error()
        self.serial_reader.start()
        self.pressure_discovery_hint = "Запитую ідентифікацію PCG-750 через ESP32…"
        self.serial_reader.send_command({"command": "identify_pressure"})
        self.logger_search_active = True
        self.logger_screen.begin_search()
        self.show_screen(self.logger_screen)
        self._scan_tick()

    def _scan_tick(self) -> None:
        if not self.running or not self.logger_search_active or self.current_screen is not self.logger_screen:
            self.scan_after = None
            return
        self.logger_screen.update_devices(self.devices, self.sensor_label, self._logger_status, self.pressure_devices, self._pressure_status, self.pressure_discovery_hint)
        self.scan_after = self.root.after(500, self._scan_tick)

    def stop_logger_search(self) -> None:
        self.logger_search_active = False
        if self.scan_after is not None:
            try:
                self.root.after_cancel(self.scan_after)
            except tk.TclError:
                pass
            self.scan_after = None
        if hasattr(self, "logger_screen"):
            self.logger_screen.stop_search()

    def return_to_logger_selection(self) -> None:
        self.start_scan()

    def confirm_selection(self) -> None:
        if self.pending_load is None:
            self.logger_screen.show_validation_error("Спочатку введіть відомості про завантаження.")
            return
        selected, placements, selected_pressure = self.logger_screen.get_selection()
        if not selected and not selected_pressure:
            self.logger_screen.show_validation_error("Оберіть щонайменше один регістратор або датчик тиску.")
            return
        invalid = []
        for mac in selected:
            shelf = placements[mac]["shelf"]
            if shelf not in {str(number) for number in range(1, 9)}:
                invalid.append(self.sensor_label(mac))
        if invalid:
            self.logger_screen.show_validation_error(
                "Для кожного обраного реєстратора вкажіть полицю від 1 до 8. Перевірте: " + ", ".join(invalid)
            )
            return
        self.selected_macs = selected
        self.selected_pressure_ids = selected_pressure
        self.logger_placements = placements
        self.stop_logger_search()
        self.cycle_review_screen.set_configuration(self.pending_load, self._review_logger_rows(), self._review_pressure_rows(), self.draft_cycle_id or "—")
        self.show_screen(self.cycle_review_screen)
        self._refresh_review_logger_statuses()

    def _review_logger_rows(self) -> list[dict]:
        return [
            {
                "mac": mac,
                "serial": self.sensor_label(mac),
                "shelf": self.logger_placements[mac]["shelf"],
                "in_product": self.logger_placements[mac]["in_product"],
                "status": self._logger_status(mac),
            }
            for mac in self.selected_macs
        ]

    def _refresh_review_logger_statuses(self) -> None:
        self.cycle_review_screen.update_device_statuses(
            {mac: self._logger_status(mac) for mac in self.selected_macs},
            {serial: self._pressure_status(serial) for serial in self.selected_pressure_ids},
            {
                serial: (
                    "—" if self.pressure_devices.get(serial) is None or self.pressure_devices[serial].pressure_mbar is None
                    else f"{self.pressure_devices[serial].pressure_mbar:.4f} mbar"
                )
                for serial in self.selected_pressure_ids
            },
        )

    def _review_pressure_rows(self) -> list[dict]:
        rows = []
        for serial in self.selected_pressure_ids:
            device = self.pressure_devices.get(serial)
            pressure = "—" if device is None or device.pressure_mbar is None else f"{device.pressure_mbar:.4f} mbar"
            label = (device.model or device.product or "Varian PCG-750") if device else "Varian PCG-750"
            identity = "серійний номер не визначено" if serial == "unknown" else f"№ {serial}"
            rows.append({"serial_number": serial, "label": f"{label} · {identity}", "pressure": pressure, "status": self._pressure_status(serial)})
        return rows

    def start_measurement(self) -> None:
        if self.pending_load is None:
            return
        if not self.selected_macs and not self.selected_pressure_ids:
            self.cycle_review_screen.show_validation_error("Не обрано жодного вимірювального пристрою. Поверніться до їх вибору.")
            return
        invalid_assignment = [
            self.sensor_label(mac)
            for mac in self.selected_macs
            if mac not in self.logger_placements
            or self.logger_placements[mac].get("shelf") not in {str(number) for number in range(1, 9)}
        ]
        if invalid_assignment:
            self.cycle_review_screen.show_validation_error(
                "Потрібно вказати полицю від 1 до 8 для реєстраторів: " + ", ".join(invalid_assignment)
            )
            return
        unavailable = [
            self.sensor_label(mac)
            for mac in self.selected_macs
            if mac not in self.devices or self._logger_status(mac) != "У мережі"
        ]
        if unavailable:
            self._refresh_review_logger_statuses()
            self.cycle_review_screen.show_validation_error(
                "Немає зв’язку з обраними реєстраторами: " + ", ".join(unavailable)
                + ". Перевірте пристрої або поверніться до їх вибору."
            )
            return
        unavailable_pressure = [
            serial for serial in self.selected_pressure_ids
            if serial not in self.pressure_devices or self._pressure_status(serial) != "У мережі"
        ]
        if unavailable_pressure:
            self._refresh_review_logger_statuses()
            self.cycle_review_screen.show_validation_error(
                "Немає актуальних показань датчика тиску: " + ", ".join(unavailable_pressure)
                + ". Перевірте з’єднання RS-232 або поверніться до вибору пристроїв."
            )
            return
        if not self._ensure_journal_healthy():
            return

        try:
            cycle_id = self.draft_cycle_id
            if cycle_id is None or self.storage.contains(cycle_id):
                messagebox.showerror("ID циклу", "ID вже зайнятий або не визначений. Відкрийте форму завантаження знову.")
                return
        except OSError as error:
            technical_ref = self.technical_log.error("Failed to allocate cycle ID", error)
            self._record_event(
                category="DATA", event_type="cycle_start_failed",
                description="Не вдалося призначити ID циклу.", object_type="cycle",
                outcome="FAILURE", details={"technical_ref": technical_ref},
            )
            messagebox.showerror("ID циклу", f"Не вдалося створити ID циклу: {error}")
            return

        metadata = CycleMetadata(
            cycle_id=cycle_id,
            product=self.pending_load.product,
            notes=self.pending_load.notes,
            started_by_user_id=self.authenticated_user.user_id if self.authenticated_user else None,
            started_by_name=self.authenticated_user.display_name if self.authenticated_user else None,
            started_by_role=self.authenticated_user.role if self.authenticated_user else None,
        )
        series_records = [
            CycleSeries(
                record_id=uuid4().hex,
                cycle_id=cycle_id,
                batch=series.batch,
                quantity=series.quantity,
            ).to_dict()
            for series in self.pending_load.series
        ]
        started_at = datetime.now()
        cycle = {
            "metadata": metadata.to_dict(),
            "record_interval_seconds": self.record_interval,
            "started_at": started_at.isoformat(timespec="seconds"),
            "series": series_records,
            "registrars": self._cycle_registrars(),
            "pressure_sensors": self._cycle_pressure_sensors(),
            "records": [],
        }
        try:
            self.storage.save_cycle(cycle)
        except (OSError, sqlite3.Error) as error:
            technical_ref = self.technical_log.error("Failed to save initial cycle record", error)
            self._record_event(
                category="DATA", event_type="cycle_start_failed",
                description="Не вдалося зберегти початкові дані циклу.",
                object_type="cycle", object_id=cycle_id, outcome="FAILURE",
                details={"technical_ref": technical_ref},
            )
            messagebox.showerror(
                "Створення циклу",
                f"Не вдалося зберегти початкові відомості циклу: {error}",
            )
            return

        try:
            self._record_event(
                category="CYCLE", event_type="cycle_started",
                description="Розпочато новий цикл моніторингу.",
                object_type="cycle", object_id=cycle_id,
                details={
                    "product": metadata.product,
                    "series": [{"batch": item["batch"], "quantity": item["quantity"]} for item in series_records],
                    "registrars": [registrar["mac"] for registrar in cycle["registrars"]],
                    "pressure_sensors": [sensor["serial_number"] for sensor in cycle["pressure_sensors"]],
                },
                strict=True,
            )
        except (AuditIntegrityError, sqlite3.Error, OSError) as error:
            try:
                self.storage.delete_cycle(cycle_id)
            except OSError as cleanup_error:
                self.technical_log.error("Failed to remove cycle file after rejected start", cleanup_error)
            messagebox.showerror("Аудиторський слід", f"Цикл збережено, але подію запуску не вдалося зареєструвати. Перевірте журнал: {error}")
            return

        self.metadata = metadata
        self.series_records = series_records
        self.started_at = started_at
        self.finished_at = None
        self.completed_cycle = None
        self.pending_load = None
        self.draft_cycle_id = None
        self.measurement_active = True
        self.history.clear()
        self.current_record_time = None
        self._interval_temperature_values.clear()
        self._interval_pressure_values.clear()
        self.cycle_record_interval = self.record_interval
        self._next_record_at = started_at + timedelta(seconds=self.cycle_record_interval)
        self.load_info_screen.set_cycle_id(cycle_id)
        self.monitor_screen.set_selected_loggers(self.selected_macs, self.selected_pressure_ids)
        self.monitor_screen.set_cycle(
            self.metadata.to_dict(),
            self.started_at,
            self.series_records,
        )
        self.show_screen(self.monitor_screen)
        self._render_monitor()

    def _cycle_registrars(self) -> list[dict]:
        return [
            {
                "mac": mac,
                "device_id": self.devices.get(mac, LoggerDevice(mac)).device_id,
                "label": self.sensor_label(mac),
                **self.logger_placements.get(mac, {}),
            }
            for mac in self.selected_macs
        ]

    def _cycle_pressure_sensors(self) -> list[dict]:
        result = []
        for serial in self.selected_pressure_ids:
            device = self.pressure_devices.get(serial, PressureDevice(serial_number=serial))
            result.append({
                "serial_number": serial,
                "product": device.product,
                "manufacturer": device.manufacturer,
                "model": device.model,
                "software_version": device.software_version,
                "label": device.model or device.product or "Varian PCG-750",
            })
        return result

    def stop_measurement(self) -> None:
        if not self.measurement_active or self.started_at is None or self.metadata is None:
            return
        if not messagebox.askyesno("Зупинити вимірювання", "Завершити поточний цикл моніторингу?", parent=self.root):
            return
        self.finished_at = datetime.now()
        self.measurement_active = False
        stored_records = CycleRows(self.storage, self.metadata.cycle_id)
        original = self.storage.details(self.metadata.cycle_id)
        cycle = {
            "metadata": self.metadata.to_dict(),
            "started_at": self.started_at.isoformat(timespec="seconds"),
            "finished_at": self.finished_at.isoformat(timespec="seconds"),
            "series": [series.copy() for series in self.series_records],
            "registrars": original.get("registrars", []),
            "pressure_sensors": original.get("pressure_sensors", []),
            "records": stored_records,
        }
        self.completed_cycle = cycle
        save_error: OSError | sqlite3.Error | None = None
        try:
            self.storage.save_cycle(cycle)
        except (OSError, sqlite3.Error) as error:
            save_error = error
            technical_ref = self.technical_log.error("Failed to save completed cycle", error)
            self._record_event(
                category="DATA", event_type="cycle_completion_save_failed",
                description="Цикл зупинено, але фінальний файл циклу не вдалося зберегти.",
                object_type="cycle", object_id=self.metadata.cycle_id,
                outcome="FAILURE", details={"technical_ref": technical_ref},
            )
            messagebox.showwarning("Збереження циклу", f"Не вдалося зберегти цикл автоматично: {error}")
        if save_error is None:
            self.recovery_cycle_available = bool(self.storage.active_cycles())
            self._record_event(
                category="CYCLE", event_type="cycle_completed",
                description="Моніторинг циклу штатно завершено.",
                object_type="cycle", object_id=self.metadata.cycle_id,
                details={
                    "record_count": len(stored_records),
                    "product": self.metadata.product,
                    "series": [{"batch": item["batch"], "quantity": item["quantity"]} for item in self.series_records],
                },
            )
            self._save_cycle_outputs(cycle)
        self.completed_screen.show_summary(self.cycle_summary_values())
        self.show_screen(self.completed_screen)

    def _save_cycle_outputs(self, cycle: dict) -> None:
        results = []
        cycle_id = cycle["metadata"]["cycle_id"]
        for kind, title in (("reports", "Звіт"), ("exports", "Дані")):
            try:
                folder = Path(self.output_paths[kind])
                folder.mkdir(parents=True, exist_ok=True)
                if kind == "reports":
                    self.export_service.open_html_report(cycle, self.cycle_summary_values(cycle),
                                                         directory=folder, open_browser=False)
                else:
                    self.export_service.export_csv(cycle, folder / f"{cycle_id}.csv")
                results.append(f"{title} збережено")
                self._record_event(category="EXPORT" if kind == "exports" else "REPORT",
                    event_type="cycle_data_export_succeeded" if kind == "exports" else "cycle_report_succeeded",
                    description=f"{title} автоматично збережено.", object_type="cycle", object_id=cycle_id)
            except (OSError, ValueError, csv.Error) as error:
                results.append(f"{title}: помилка — {error}")
                self.technical_log.error(f"Automatic {kind} failed", error)
        try:
            backup_database(self.storage.directory / "history.sqlite3", Path(self.output_paths["backups"]))
            results.append("Резервну копію створено")
        except (OSError, sqlite3.Error) as error:
            results.append(f"Резервна копія: помилка — {error}")
            self.technical_log.error("Cycle backup failed", error)
        self.completed_screen.set_output_status(" · ".join(results))

    def _view_saved_output(self, kind: str) -> None:
        import webbrowser
        if self.completed_cycle is None:
            return
        cycle_id = self.completed_cycle["metadata"]["cycle_id"]
        name = f"report_{cycle_id}.html" if kind == "reports" else f"{cycle_id}.csv"
        path = Path(self.output_paths[kind]) / name
        if not path.exists():
            messagebox.showinfo("Перегляд", "Збережений файл не знайдено.", parent=self.root)
            return
        webbrowser.open(path.resolve().as_uri())

    def view_saved_report(self) -> None:
        self._view_saved_output("reports")

    def view_saved_data(self) -> None:
        self._view_saved_output("exports")

    def _monitoring_snapshot(self) -> dict | None:
        if not self.measurement_active or self.metadata is None or self.started_at is None:
            return None
        cycle = self.storage.details(self.metadata.cycle_id)
        cycle["records"] = CycleRows(self.storage, self.metadata.cycle_id)
        cycle["snapshot_at"] = datetime.now().isoformat(timespec="seconds")
        return cycle

    def cycle_summary_values(self, cycle: dict | None = None) -> list[tuple[str, str]]:
        cycle = cycle if cycle is not None else self.completed_cycle
        if cycle is None:
            return []
        started = datetime.fromisoformat(cycle["started_at"])
        finished = datetime.fromisoformat(cycle.get("snapshot_at") or cycle["finished_at"])
        seconds = int((finished - started).total_seconds())
        duration = f"{seconds // 3600:02d}:{(seconds % 3600) // 60:02d}:{seconds % 60:02d}"
        metadata = cycle["metadata"]
        values = [
            ("ID циклу", metadata["cycle_id"]),
            ("Препарат", metadata["product"]),
        ]
        series_records = cycle.get("series", [])
        if series_records:
            for index, series in enumerate(series_records, start=1):
                values.extend([
                    (f"Серія {index}", str(series["batch"])),
                    (f"Кількість {index}", str(series["quantity"])),
                ])
        elif metadata.get("batch"):
            # Keep previously saved single-series cycles readable.
            values.append(("Серія", metadata["batch"]))
        values.extend([
            ("Примітки", metadata.get("notes") or "—"),
            ("Дата початку", started.strftime("%d.%m.%Y")),
            ("Час початку", started.strftime("%H:%M:%S")),
            *(([("Статус", "Моніторинг триває"), ("Станом на", finished.strftime("%d.%m.%Y %H:%M:%S"))]
               if cycle.get("snapshot_at") else
               [("Дата завершення", finished.strftime("%d.%m.%Y")), ("Час завершення", finished.strftime("%H:%M:%S"))])),
            ("Тривалість моніторингу", duration),
            ("Кількість датчиків температури", str(len(cycle["registrars"]))),
            ("Кількість датчиків тиску", str(len(cycle.get("pressure_sensors", [])))),
            ("Кількість записів", str(len(cycle["records"]))),
        ])
        extrema = {}
        for record in cycle["records"]:
            for kind in ("values", "pressures"):
                for value in record.get(kind, {}).values():
                    if value is not None:
                        low, high = extrema.get(kind, (value, value))
                        extrema[kind] = (min(low, value), max(high, value))
        if "values" in extrema:
            values.extend([
                ("Мінімальна температура", f"{extrema['values'][0]:.1f} °C"),
                ("Максимальна температура", f"{extrema['values'][1]:.1f} °C"),
            ])
        if "pressures" in extrema:
            values.extend([
                ("Мінімальний тиск", f"{extrema['pressures'][0]:.4f} mbar"),
                ("Максимальний тиск", f"{extrema['pressures'][1]:.4f} mbar"),
            ])
        return values

    def export_interim_data(self) -> None:
        self.export_data(interim=True)

    def export_data(self, interim: bool = False) -> None:
        cycle = self._monitoring_snapshot() if interim else self.completed_cycle
        if cycle is None:
            messagebox.showinfo("Експорт", "Спочатку зупиніть вимірювання.")
            return
        if not self._ensure_journal_healthy():
            return
        path = filedialog.asksaveasfilename(
            title="Експорт даних датчиків",
            defaultextension=".csv",
            filetypes=[("CSV", "*.csv")],
            initialfile=f"{cycle['metadata']['cycle_id']}{'_interim' if interim else ''}.csv",
        )
        if not path:
            return
        cycle_id = cycle["metadata"]["cycle_id"]
        try:
            self.export_service.export_csv(cycle, path)
        except (OSError, csv.Error) as error:
            technical_ref = self.technical_log.error("Sensor data export failed", error)
            self._record_event(
                category="EXPORT", event_type="cycle_data_export_failed",
                description="Не вдалося експортувати вимірювання циклу.",
                object_type="cycle", object_id=cycle_id, outcome="FAILURE",
                details={"format": "CSV", "technical_ref": technical_ref},
            )
            messagebox.showerror("Експорт даних", f"Експорт не виконано: {error}")
            return
        self._record_event(
            category="EXPORT", event_type="cycle_data_export_succeeded",
            description="Експортовано вимірювання циклу.", object_type="cycle", object_id=cycle_id,
            details={"format": "CSV", "record_count": len(cycle["records"]), "file_name": Path(path).name, "interim": interim},
        )
        messagebox.showinfo("Експорт", f"Дані збережено у файл:\n{path}")

    def generate_interim_report(self) -> None:
        self.generate_report(interim=True)

    def generate_report(self, interim: bool = False) -> None:
        cycle = self._monitoring_snapshot() if interim else self.completed_cycle
        if cycle is None:
            messagebox.showinfo("Звіт", "Спочатку зупиніть вимірювання.")
            return
        if not self._ensure_journal_healthy():
            return
        cycle_id = cycle["metadata"]["cycle_id"]
        try:
            report_path = self.export_service.open_html_report(cycle, self.cycle_summary_values(cycle))
        except (OSError, ValueError) as error:
            technical_ref = self.technical_log.error("Cycle report generation failed", error)
            self._record_event(
                category="REPORT", event_type="cycle_report_failed",
                description="Не вдалося сформувати звіт циклу.", object_type="cycle", object_id=cycle_id,
                outcome="FAILURE", details={"format": "HTML", "technical_ref": technical_ref},
            )
            messagebox.showerror("Звіт", f"Не вдалося сформувати звіт: {error}")
            return
        self._record_event(
            category="REPORT", event_type="cycle_report_succeeded",
            description="Сформовано звіт циклу.", object_type="cycle", object_id=cycle_id,
            details={"format": "HTML", "file_name": report_path.name},
        )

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
        for _ in range(512):
            try:
                message = self.serial_reader.messages.get_nowait()
            except queue.Empty:
                break
            self._process_message(message)

    def _process_message(self, message: dict) -> None:
        message_type = message.get("type")
        if message_type == "pressure_transaction" and message.get("pid") == 221:
            rx_bytes = int(message.get("rx_bytes", 0) or 0)
            tx_hex = str(message.get("tx_hex") or "")
            rx_hex = str(message.get("rx_hex") or "—")
            crc = "так" if message.get("crc_ok") is True else "ні"
            self.pressure_discovery_hint = (
                f"PCG-750 PID 221 · TX {tx_hex} · RX {rx_bytes} байт ({rx_hex}) · CRC: {crc}"
            )
            return
        if message_type == "pressure_probe":
            if message.get("reading_ok") is True:
                raw_pressure = message.get("pressure_mbar")
                if not isinstance(raw_pressure, (int, float, str)):
                    self.pressure_discovery_hint = "PCG-750 відповів на PID 221, але значення тиску некоректне."
                    return
                try:
                    pressure = float(raw_pressure)
                    response_bytes = int(message.get("response_bytes", 0))
                    self.pressure_discovery_hint = (
                        f"PCG-750: PID 221 відповів · {pressure:.6f} mbar · RX: {response_bytes} байт. "
                        "Серійний номер поки не отримано."
                    )
                except (TypeError, ValueError, OverflowError):
                    self.pressure_discovery_hint = "PCG-750 відповів на PID 221, але значення тиску некоректне."
            else:
                try:
                    response_bytes = int(message.get("response_bytes", 0))
                    request_bytes = int(message.get("request_bytes", 0))
                    request_hex = str(message.get("request_hex") or "")
                except (TypeError, ValueError):
                    response_bytes, request_bytes, request_hex = 0, 0, ""
                self.pressure_discovery_hint = (
                    f"PCG-750: PID 221 також не відповів · RX: {response_bytes} байт · "
                    f"TX: {request_bytes}/11 байт · {request_hex}"
                )
            return
        if message_type == "pressure_discovery":
            if message.get("detected") is True:
                serial = str(message.get("serial_number") or "").strip()
                self.pressure_discovery_hint = f"PCG-750 відповів на RS-232 · серійний номер {serial}. Отримую ідентифікацію…"
            else:
                error_messages = {
                    1: "відповідь не надійшла за 1,5 с",
                    2: "отримано неповний пакет",
                    3: "помилка CRC",
                    4: "неочікуваний тип відповіді",
                    5: "у відповіді інший PID",
                    6: "невідповідна довжина пакета",
                    7: "невідповідна довжина даних серійного номера",
                }
                try:
                    error_code = int(message.get("error_code", 0))
                    response_bytes = int(message.get("response_bytes", 0))
                    request_pid = int(message.get("request_pid", 0))
                    request_bytes = int(message.get("request_bytes", 0))
                    request_hex = str(message.get("request_hex") or "")
                except (TypeError, ValueError):
                    error_code, response_bytes = 0, 0
                    request_pid, request_bytes, request_hex = 0, 0, ""
                reason = error_messages.get(error_code, "невідома помилка відповіді")
                self.pressure_discovery_hint = (
                    f"PCG-750: {reason} · RX: {response_bytes} байт · "
                    f"PID {request_pid}, TX: {request_bytes}/11 байт · {request_hex}"
                )
            return
        if message_type in {"pressure_identification", "pressure_reading"}:
            self._process_pressure_message(message)
            return
        if message_type == "connection":
            new_status = "Підключено" if message.get("connected") else "Немає підключення"
            if new_status != self.com_status:
                old_status = self.com_status
                self.com_status = new_status
                self._record_event(
                    category="SYSTEM",
                    event_type="receiver_connection_restored" if message.get("connected") else "receiver_connection_lost",
                    description="Відновлено зв’язок з ESP32." if message.get("connected") else "Втрачено зв’язок з ESP32.",
                    object_type="receiver", object_id=self.com_port,
                    outcome="SUCCESS" if message.get("connected") else "WARNING",
                    details={
                        "old_status": old_status,
                        "new_status": new_status,
                        "cycle_id": self.metadata.cycle_id if self.metadata else None,
                        "technical_ref": message.get("technical_ref"),
                    },
                    system_actor=True,
                )
            return
        if message_type == "status":
            event = message.get("event")
            old_status = self.esp32_status
            if event == "started":
                self.esp32_status = "Запущено"
            elif event == "running":
                self.esp32_status = "Працює"
            if self.esp32_status != old_status:
                self._record_event(
                    category="SYSTEM", event_type="receiver_status_changed",
                    description=f"Стан ESP32 змінено: {old_status} → {self.esp32_status}.",
                    object_type="receiver", object_id=self.com_port,
                    details={"old_status": old_status, "new_status": self.esp32_status, "cycle_id": self.metadata.cycle_id if self.metadata else None},
                    system_actor=True,
                )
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
        if temperature is not None and math.isfinite(temperature):
            device.temperature = temperature
            device.temperature_seen_at = device.last_seen
            if self.measurement_active and mac in self.selected_macs:
                self._interval_temperature_values[mac] = temperature
        if voltage is not None:
            device.voltage = voltage

    def _process_pressure_message(self, message: dict) -> None:
        serial = str(message.get("serial_number") or "").strip()
        if not serial:
            return
        # The receiver currently supports one PCG on UART2. Its provisional
        # identity must not create a second device when PID 207 succeeds.
        if serial == "unknown":
            if message.get("reading_ok") is not True:
                return
            if any(key != "unknown" for key in self.pressure_devices):
                return
        elif not serial.isdecimal() or int(serial) == 0:
            return
        elif message.get("type") == "pressure_reading" and message.get("reading_ok") is not True and serial not in self.pressure_devices:
            return
        elif message.get("type") == "pressure_identification" or message.get("reading_ok") is True:
            old = self.pressure_devices.pop("unknown", None)
            if old is not None:
                old.serial_number = serial
                self.pressure_devices.setdefault(serial, old)
                if "unknown" in self.selected_pressure_ids:
                    self.selected_pressure_ids = [serial if key == "unknown" else key for key in self.selected_pressure_ids]
                if "unknown" in self._interval_pressure_values:
                    self._interval_pressure_values[serial] = self._interval_pressure_values.pop("unknown")
                self._pressure_states.pop("unknown", None)
            for key in list(self.pressure_devices):
                if key != serial:
                    del self.pressure_devices[key]
                    self._pressure_states.pop(key, None)
        device = self.pressure_devices.setdefault(serial, PressureDevice(serial_number=serial))
        now = datetime.now()
        if message.get("type") == "pressure_identification":
            self.pressure_discovery_hint = f"Знайдено PCG-750 · серійний номер {serial}."
            for field in ("product", "manufacturer", "model", "software_version"):
                value = message.get(field)
                if isinstance(value, str):
                    setattr(device, field, value.strip())
            return

        device.last_attempt_at = now
        reading_ok = message.get("reading_ok") is True
        raw_value = message.get("pressure_mbar")
        pressure = math.nan
        if isinstance(raw_value, (int, float, str)):
            try:
                pressure = float(raw_value)
            except (ValueError, OverflowError):
                pass
        if reading_ok and math.isfinite(pressure):
            device.pressure_mbar = pressure
            device.last_response_at = now
            device.last_valid_at = now
            device.last_reading_ok = True
            device.readings += 1
            if serial == "unknown":
                self.pressure_discovery_hint = "Отримую показання тиску PCG-750; серійний номер ще не визначено."
            if self.measurement_active and serial in self.selected_pressure_ids:
                self._interval_pressure_values[serial] = pressure
        else:
            device.last_reading_ok = False

    def _pressure_status(self, serial: str) -> str:
        device = self.pressure_devices.get(serial)
        if device is None or device.last_valid_at is None:
            status = "Очікування"
        elif (datetime.now() - device.last_valid_at).total_seconds() > PRESSURE_OFFLINE_TIMEOUT_SECONDS:
            status = "Не в мережі"
        else:
            status = "У мережі"
        old_status = self._pressure_states.get(serial)
        if old_status in {"У мережі", "Не в мережі"} and status in {"У мережі", "Не в мережі"} and status != old_status:
            self._record_event(
                category="DEVICE",
                event_type="pressure_connection_lost" if status == "Не в мережі" else "pressure_connection_restored",
                description=f"Зв’язок із датчиком тиску PCG-750 № {serial} {'втрачено' if status == 'Не в мережі' else 'відновлено'}.",
                object_type="pressure_sensor", object_id=serial,
                outcome="WARNING" if status == "Не в мережі" else "SUCCESS",
                details={"old_status": old_status, "new_status": status, "cycle_id": self.metadata.cycle_id if self.metadata else None},
                system_actor=True,
            )
        self._pressure_states[serial] = status
        return status

    def _schedule_update(self) -> None:
        if self.running:
            self.update_after = self.root.after(UI_REFRESH_MS, self._update_interface)

    def _daily_backup(self) -> None:
        import threading
        today = datetime.now().date().isoformat()
        marker = self.project_dir / "daily_backup.json"
        if self._last_backup_day == today:
            return
        import json
        self._last_backup_day = today
        source = self.storage.directory / "history.sqlite3"
        destination = Path(self.output_paths["backups"])
        def run():
            try:
                if marker.exists() and json.loads(marker.read_text(encoding="utf-8")).get("date") == today:
                    return
                backup_database(source, destination)
                marker.write_text(json.dumps({"date": today}), encoding="utf-8")
            except (OSError, ValueError, sqlite3.Error) as error:
                self.technical_log.error("Daily backup failed", error)
        threading.Thread(target=run, daemon=True).start()

    def _update_interface(self) -> None:
        self._daily_backup()
        if self.current_screen is self.settings_screen:
            self.settings_screen.diagnostics.configure(text=f"ESP32: {self.esp32_status} · COM: {self.com_status} · {self.com_port}")
        self.update_after = None
        if not self.running:
            return
        self._process_messages()
        if self.logger_search_active and self.current_screen is self.logger_screen:
            self.logger_screen.update_devices(self.devices, self.sensor_label, self._logger_status, self.pressure_devices, self._pressure_status, self.pressure_discovery_hint)
        elif self.current_screen is self.cycle_review_screen and (self.selected_macs or self.selected_pressure_ids):
            self._refresh_review_logger_statuses()
        if self.measurement_active:
            self._check_record_interval()
            if self.current_screen is self.monitor_screen:
                self._render_monitor()
            elif self.current_screen is self.main_menu_screen:
                self._refresh_menu_live()
        self._schedule_update()

    def _check_record_interval(self) -> None:
        if not self.selected_macs and not self.selected_pressure_ids:
            return
        now = datetime.now()
        if self._next_record_at is None:
            self._next_record_at = now.replace(microsecond=0) + timedelta(seconds=self.cycle_record_interval)
            return
        while now >= self._next_record_at:
            self._create_snapshot(self._next_record_at)
            if not self.measurement_active:
                return
            self._next_record_at += timedelta(seconds=self.cycle_record_interval)

    def _create_snapshot(self, record_time: datetime) -> None:
        values = {mac: self._interval_temperature_values.get(mac) for mac in self.selected_macs}
        pressures = {serial: self._interval_pressure_values.get(serial) for serial in self.selected_pressure_ids}
        record = HistoryRecord(record_time, values, pressures)
        if self.metadata is None:
            return
        try:
            self.storage.append(self.metadata.cycle_id, record)
        except sqlite3.Error as error:
            self.technical_log.error("Historical record write failed", error)
            self.measurement_active = False
            messagebox.showerror("Збереження", f"Запис призупинено через помилку SQLite: {error}")
            return
        self.history.append(record)
        self._interval_temperature_values.clear()
        self._interval_pressure_values.clear()
        while len(self.history) > MAX_HISTORY_RECORDS:
            self.history.pop(0)

    def _render_monitor(self) -> None:
        macs, header_texts = ordered_channels(self.selected_macs, self.selected_pressure_ids, self.logger_placements, self.sensor_label)
        if self.monitor_screen.selected_macs != macs:
            self.monitor_screen.set_selected_loggers(macs, self.selected_pressure_ids)

        now = datetime.now()
        live_values = [now.strftime("%d.%m.%Y"), now.strftime("%H:%M:%S")]
        for mac in macs:
            device = self.devices.get(mac)
            value = device.temperature if device and self._logger_status(mac) == "У мережі" else None
            live_values.append(temperature_text(value))
        for serial in self.selected_pressure_ids:
            device = self.pressure_devices.get(serial)
            value = device.pressure_mbar if device and self._pressure_status(serial) == "У мережі" else None
            live_values.append(pressure_text(value))
        self.monitor_screen.render(
            header_texts,
            self.history,
            live_values,
            f"ESP32: {self.esp32_status}    COM: {self.com_status}    Порт: {self.com_port}",
            (
                f"Регістраторів: {len(self.selected_macs)}    Датчиків тиску: {len(self.selected_pressure_ids)}    Записів: {len(self.history)}    "
                f"Інтервал запису: {self.cycle_record_interval} с"
            ),
        )

    def _logger_status(self, mac: str) -> str:
        device = self.devices.get(mac)
        if device is None or device.last_seen is None:
            return "Очікування"
        status = "Не в мережі" if (datetime.now() - device.last_seen).total_seconds() > OFFLINE_TIMEOUT_SECONDS else "У мережі"
        old_status = self._logger_states.get(mac)
        if old_status in {"У мережі", "Не в мережі"} and status != old_status:
            self._record_event(
                category="DEVICE",
                event_type="logger_connection_lost" if status == "Не в мережі" else "logger_connection_restored",
                description=f"Зв’язок із реєстратором {self.sensor_label(mac)} {'втрачено' if status == 'Не в мережі' else 'відновлено'}.",
                object_type="logger", object_id=self.sensor_label(mac),
                outcome="WARNING" if status == "Не в мережі" else "SUCCESS",
                details={"mac": mac, "old_status": old_status, "new_status": status, "cycle_id": self.metadata.cycle_id if self.metadata else None},
                system_actor=True,
            )
        self._logger_states[mac] = status
        return status

    def sensor_label(self, mac: str) -> str:
        device = self.devices.get(mac)
        if device is not None and device.device_id:
            return device.device_id
        return "Серійний номер не визначено"

    def close(self) -> None:
        if self.measurement_active:
            title = "Виконується моніторинг"
            prompt = (
                "Збір вимірювань буде призупинено. Дані та активний цикл збережуться. "
                "Після наступного входу моніторинг можна буде продовжити. Закрити LyoStalker?"
            )
        else:
            title = "Завершення роботи"
            prompt = "Ви дійсно бажаєте закрити LyoStalker?"
        if not messagebox.askyesno(title, prompt, parent=self.root):
            return

        self.running = False
        try:
            if self.audit_session_id is None:
                raise AuditIntegrityError("Попередній сеанс не було зареєстровано через помилку цілісності.")
            self.audit_log.end_session(
                self.audit_session_id,
                active_cycle_id=self.metadata.cycle_id if self.measurement_active and self.metadata else None,
            )
        except (OSError, AuditIntegrityError, sqlite3.Error) as error:
            self.technical_log.error("Failed to record application shutdown", error)
            messagebox.showwarning("Аудиторський слід", f"Не вдалося зареєструвати завершення програми: {error}")
        self.technical_log.info(f"Application session ended: {self.audit_session_id}")
        self.serial_reader.stop()
        for timer in (self.scan_after, self.update_after):
            if timer is not None:
                try:
                    self.root.after_cancel(timer)
                except tk.TclError:
                    pass
        self.technical_log.close()
        self.storage.close()
        self.root.destroy()

