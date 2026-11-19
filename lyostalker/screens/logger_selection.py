"""Timed logger search and logger selection screen."""

import tkinter as tk
from tkinter import ttk


class LoggerSelectionScreen(ttk.Frame):
    def __init__(self, parent: tk.Misc, on_back, on_rescan, on_confirm) -> None:
        super().__init__(parent)
        self.on_confirm = on_confirm
        self.selection_vars: dict[str, tk.BooleanVar] = {}
        self.logger_vars: dict[str, dict[str, tk.StringVar]] = {}

        self.title = ttk.Label(self, text="Оберіть логери для моніторингу", font=("Arial", 20, "bold"))
        self.title.pack(pady=(20, 10))
        self.count_label = ttk.Label(self, text="", font=("Arial", 13))
        self.count_label.pack(pady=(0, 10))

        self.scan_banner = ttk.Frame(self)
        ttk.Label(self.scan_banner, text="Пошук логерів", font=("Arial", 15, "bold")).pack(pady=(8, 2))
        self.progress = ttk.Progressbar(self.scan_banner, mode="indeterminate", length=450)
        self.progress.pack(pady=2)
        self.remaining_label = ttk.Label(self.scan_banner, text="", font=("Arial", 12))
        self.remaining_label.pack(pady=(2, 8))

        container = ttk.Frame(self)
        self.table_container = container
        container.pack(fill="both", expand=True, padx=30, pady=10)
        self.canvas = tk.Canvas(container, highlightthickness=0)
        scrollbar = ttk.Scrollbar(container, orient="vertical", command=self.canvas.yview)
        self.list_frame = ttk.Frame(self.canvas)
        self.list_frame.bind(
            "<Configure>",
            lambda _event: self.canvas.configure(scrollregion=self.canvas.bbox("all")),
        )
        self.canvas_window = self.canvas.create_window((0, 0), window=self.list_frame, anchor="nw")
        self.canvas.configure(yscrollcommand=scrollbar.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        self.canvas.bind(
            "<Configure>",
            lambda event: self.canvas.itemconfigure(self.canvas_window, width=event.width),
        )

        buttons = ttk.Frame(self)
        buttons.pack(fill="x", padx=30, pady=(5, 20))
        self.back_button = ttk.Button(buttons, text="Назад", command=on_back)
        self.back_button.pack(side="left")
        self.rescan_button = ttk.Button(buttons, text="Повторити пошук", style="Action.TButton", command=on_rescan)
        self.rescan_button.pack(side="left", padx=8)
        self.confirm_button = ttk.Button(
            buttons, text="Підтвердити вибір", style="Action.TButton", command=self.on_confirm
        )
        self.confirm_button.pack(side="right")

    def begin_scan(self, duration_seconds: int) -> None:
        self.title.configure(text="Пошук логерів")
        self.count_label.configure(text="Пошук логерів — таблиця поки неактивна")
        self.remaining_label.configure(text=f"Залишилося: {duration_seconds} с")
        self.scan_banner.pack(fill="x", padx=30, pady=(8, 0), before=self.table_container)
        for widget in self.list_frame.winfo_children():
            widget.destroy()
        self._create_header()
        self.progress.start(10)
        self._set_search_controls(True)

    def update_countdown(self, seconds: int) -> None:
        self.remaining_label.configure(text=f"Залишилося: {seconds} с")

    def finish_scan(self, devices: dict, label_for_device) -> None:
        self.progress.stop()
        self.scan_banner.pack_forget()
        self.title.configure(text="Оберіть логери для моніторингу")
        self.count_label.configure(text=f"Пошук завершено · знайдено логерів: {len(devices)}")
        for widget in self.list_frame.winfo_children():
            widget.destroy()
        self._create_header()
        for mac, device in sorted(devices.items(), key=lambda item: label_for_device(item[0])):
            self._create_logger_row(mac, device, label_for_device(mac))
        self._set_search_controls(False)

    def _set_search_controls(self, searching: bool) -> None:
        state = "disabled" if searching else "normal"
        self.back_button.configure(state=state)
        self.rescan_button.configure(state=state)
        self.confirm_button.configure(state=state)

    def _create_header(self) -> None:
        header = ttk.Frame(self.list_frame)
        header.pack(fill="x", pady=(0, 5))
        for label, width in [
            ("Обрати", 8), ("ID логера", 18), ("Сигнал", 10),
            ("Батарея", 10), ("Розташування", 20), ("№ полиці", 12), ("Нотатка", 28),
        ]:
            ttk.Label(header, text=label, width=width, font=("Arial", 10, "bold")).pack(side="left")

    def _create_logger_row(self, mac: str, device, device_label: str) -> None:
        row = ttk.Frame(self.list_frame)
        row.pack(fill="x", pady=3)
        if mac not in self.selection_vars:
            self.selection_vars[mac] = tk.BooleanVar(value=True)
        ttk.Checkbutton(row, variable=self.selection_vars[mac]).pack(side="left", padx=(10, 15))
        ttk.Label(row, text=device_label, width=18, font=("Arial", 11)).pack(side="left")
        rssi = "—" if device.rssi is None else f"{device.rssi} dBm"
        ttk.Label(row, text=rssi, width=10).pack(side="left")
        voltage = "—" if device.voltage is None else f"{device.voltage:.2f} V"
        ttk.Label(row, text=voltage, width=10).pack(side="left")

        if mac not in self.logger_vars:
            self.logger_vars[mac] = {
                "location": tk.StringVar(value="Не в продукті"),
                "shelf": tk.StringVar(),
                "note": tk.StringVar(),
            }
        fields = self.logger_vars[mac]
        ttk.Combobox(
            row,
            textvariable=fields["location"],
            values=("В продукті", "Не в продукті"),
            state="readonly",
            width=18,
        ).pack(side="left", padx=2)
        ttk.Entry(row, textvariable=fields["shelf"], width=10).pack(side="left", padx=2)
        ttk.Entry(row, textvariable=fields["note"], width=24).pack(side="left", padx=2)

    def get_selection(self, available_macs: set[str]) -> tuple[list[str], dict[str, dict]]:
        selected = [
            mac for mac, variable in self.selection_vars.items()
            if mac in available_macs and variable.get()
        ]
        placements = {}
        for mac in selected:
            fields = self.logger_vars[mac]
            placements[mac] = {
                "in_product": fields["location"].get() == "В продукті",
                "shelf": fields["shelf"].get().strip(),
                "note": fields["note"].get().strip(),
            }
        return selected, placements

