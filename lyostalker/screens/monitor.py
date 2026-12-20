"""Main measurement screen and its temperature tables."""

import tkinter as tk
from tkinter import ttk
from pathlib import Path

from lyostalker.config import APP_VERSION
from lyostalker.ui_theme import COLOR, ELEMENT


ADD_COLUMN = "add_logger"
PRESSURE_PREFIX = "pressure:"


class MonitorScreen(ttk.Frame):
    DATE_WIDTH = 100
    TIME_WIDTH = 100
    LOGGER_WIDTH = 205
    ADD_WIDTH = 190
    HEADER_HEIGHT = 104

    def __init__(
        self,
        parent: tk.Misc,
        project_dir: Path,
        on_stop,
        on_report,
        on_export,
        on_settings,
        on_add_logger,
        on_menu,
    ) -> None:
        super().__init__(parent)
        self.on_add_logger = on_add_logger
        style = ttk.Style(self)
        style.configure("Monitor.TFrame", background=COLOR["background"])
        style.configure("Monitor.TLabel", background=COLOR["background"], foreground=COLOR["text"])
        style.configure("Monitor.TButton", background=COLOR["primary"], foreground=COLOR["surface"], padding=(14, 10))
        style.map("Monitor.TButton", background=[("active", COLOR["primary_hover"])])
        self.configure(style="Monitor.TFrame")
        self._rendered_records = 0
        self._last_record = None
        self.selected_macs: list[str] = []
        self.selected_pressure_ids: list[str] = []
        self.header_labels: dict[str, ttk.Label | ttk.Button] = {}
        self.header_columns: tuple[str, ...] = ()
        self.header_widths: dict[str, int] = {}

        self.top_frame = ttk.Frame(self, style="Monitor.TFrame")
        self.top_frame.pack(fill="x", padx=12, pady=(12, 10))
        self._create_header(project_dir)

        self.history_frame = ttk.Frame(self)
        self.history_frame.pack(fill="both", expand=True, padx=10, pady=5)

        self.tree_history = ttk.Treeview(
            self.history_frame,
            columns=("date", "time"),
            show="",
        )
        self.tree_history.tag_configure("row_even", background="#FFFFFF")
        self.tree_history.tag_configure("row_odd", background="#F2F3F5")

        self.header_canvas = tk.Canvas(
            self.history_frame,
            height=self.HEADER_HEIGHT,
            highlightthickness=0,
            background=COLOR["surface"],
        )
        self.header_inner = ttk.Frame(self.header_canvas)
        self.header_window = self.header_canvas.create_window((0, 0), window=self.header_inner, anchor="nw")
        self.header_canvas.pack(fill="x", expand=False)
        self.tree_history.pack(fill="both", expand=True)

        self.live_frame = ttk.LabelFrame(self, text="Поточні значення")
        self.live_frame.pack(fill="x", padx=10, pady=(5, 5))
        self.tree_live = ttk.Treeview(
            self.live_frame,
            columns=("date", "time"),
            show="",
            height=1,
            style="Live.Treeview",
        )
        self.tree_live.pack(fill="x")
        self._configure_columns(["date", "time"])

        self.scrollbar_x = ttk.Scrollbar(self, orient="horizontal", command=self.scroll_both)
        self.scrollbar_x.pack(fill="x", padx=10, pady=(0, 5))
        self.tree_history.configure(xscrollcommand=self.update_scrollbar)
        self.tree_live.configure(xscrollcommand=self.update_scrollbar)

        buttons = ttk.Frame(self)
        buttons.pack(fill="x", padx=10, pady=(5, 8))
        ttk.Button(buttons, text="ГОЛОВНЕ МЕНЮ", style="Monitor.TButton", command=on_menu).pack(side="left", padx=(0, 8))
        ttk.Button(buttons, text="Зупинити вимірювання", style="Action.TButton", command=on_stop).pack(
            side="left", padx=(0, 8)
        )
        ttk.Button(buttons, text="Сформувати звіт", style="Action.TButton", command=on_report).pack(
            side="left", padx=8
        )
        ttk.Button(buttons, text="Експорт даних", style="Action.TButton", command=on_export).pack(
            side="left", padx=8
        )
        ttk.Button(buttons, text="Налаштування", style="Action.TButton", command=on_settings).pack(
            side="left", padx=8
        )

        self.connection_label = ttk.Label(self, text="", anchor="w", font=("Arial", 12))
        self.connection_label.pack(fill="x", padx=12, pady=3)
        self.counters_label = ttk.Label(self, text="", anchor="w", font=("Arial", 12))
        self.counters_label.pack(fill="x", padx=12, pady=(3, 8))

    def _create_header(self, project_dir: Path) -> None:
        logo_path = project_dir / "img" / "BLF_Logo.png"
        try:
            self.company_logo = tk.PhotoImage(file=str(logo_path))
            shrink_factor = max(1, (self.company_logo.width() + 159) // 160)
            if shrink_factor > 1:
                self.company_logo = self.company_logo.subsample(shrink_factor, shrink_factor)
            logo = ttk.Label(self.top_frame, image=self.company_logo)
        except tk.TclError:
            logo = ttk.Label(
                self.top_frame,
                text="БІОЛІК ФАРМА",
                font=("Arial", 15, "bold"),
                foreground="#1765B3",
            )
        self.top_frame.columnconfigure(1, weight=1)
        self.top_frame.columnconfigure(2, minsize=ELEMENT["user_badge_width"] + 24)
        logo.grid(row=0, column=0, sticky="w", padx=(0, 25))
        self.version_label = ttk.Label(
            self.top_frame,
            text=f"LyoStalker v{APP_VERSION}",
            font=("Arial", 11, "bold"),
        )
        self.version_label.grid(row=1, column=2, sticky="e", padx=(0, 10), pady=(4, 0))
        self.cycle_info_label = ttk.Label(
            self.top_frame,
            text="ID циклу: —\nПрепарат: —\nПочаток: —",
            font=("Arial", 12),
            justify="center",
            anchor="center",
        )
        self.cycle_info_label.grid(row=0, column=1, rowspan=2, sticky="ew")

    def set_cycle(
        self,
        metadata: dict[str, str],
        started_at,
        series: list[dict[str, str | int]] | None = None,
    ) -> None:
        if series:
            if len(series) == 1:
                series_text = f"Серія: {series[0]['batch']}"
            else:
                series_text = f"Серій у завантаженні: {len(series)}"
        elif metadata.get("batch"):
            series_text = f"Серія: {metadata['batch']}"
        else:
            series_text = "Серій: —"
        self.cycle_info_label.configure(
            text=(
                f"ID циклу: {metadata['cycle_id']}\n"
                f"Препарат: {metadata['product']} · {series_text}\n"
                f"Початок: {started_at:%d.%m.%Y %H:%M:%S}"
            )
        )

    def set_selected_loggers(self, selected_macs: list[str], selected_pressure_ids: list[str] | None = None) -> None:
        self._rendered_records = 0
        self._last_record = None
        self.selected_macs = list(selected_macs)
        self.selected_pressure_ids = list(selected_pressure_ids or [])
        columns = ["date", "time"] + self.selected_macs + [PRESSURE_PREFIX + serial for serial in self.selected_pressure_ids]
        self.tree_history["columns"] = columns
        self.tree_live["columns"] = columns
        self._configure_columns(columns)
        for item in self.tree_history.get_children():
            self.tree_history.delete(item)
        for item in self.tree_live.get_children():
            self.tree_live.delete(item)

    def _configure_columns(self, columns: list[str]) -> None:
        widths = {"date": self.DATE_WIDTH, "time": self.TIME_WIDTH, ADD_COLUMN: self.ADD_WIDTH}
        widths.update({mac: self.LOGGER_WIDTH for mac in self.selected_macs})
        widths.update({PRESSURE_PREFIX + serial: self.LOGGER_WIDTH for serial in self.selected_pressure_ids})
        self.header_widths = widths
        for tree in (self.tree_history, self.tree_live):
            for column in columns:
                width = widths.get(column, self.LOGGER_WIDTH)
                tree.column(column, width=width, minwidth=width, stretch=False, anchor="center")

        if tuple(columns) != self.header_columns:
            for widget in self.header_inner.winfo_children():
                widget.destroy()
            self.header_labels = {}
            for column in columns:
                width = widths.get(column, self.LOGGER_WIDTH)
                cell = ttk.Frame(self.header_inner, width=width, height=self.HEADER_HEIGHT)
                cell.pack(side="left", fill="y")
                cell.pack_propagate(False)
                if column == ADD_COLUMN:
                    label = ttk.Button(
                        cell,
                        text="＋ Додати регістратор",
                        command=self.on_add_logger,
                    )
                else:
                    label = ttk.Label(
                        cell,
                        text="",
                        anchor="center",
                        justify="center",
                        font=("Arial", 10, "bold"),
                        padding=(4, 3),
                    )
                label.pack(fill="both", expand=True)
                self.header_labels[column] = label
            self.header_columns = tuple(columns)

        total_width = sum(widths.get(column, self.LOGGER_WIDTH) for column in columns)
        self.header_canvas.itemconfigure(self.header_window, width=total_width, height=self.HEADER_HEIGHT)
        self.header_canvas.configure(scrollregion=(0, 0, total_width, self.HEADER_HEIGHT))

    def render(
        self,
        header_texts: dict[str, str],
        history: list,
        live_values: list[str],
        connection_text: str,
        counters_text: str,
    ) -> None:
        for column, label in self.header_labels.items():
            label.configure(text=header_texts.get(column, ""))
        if self._rendered_records > len(history) or (
            self._rendered_records and history[self._rendered_records - 1] is not self._last_record
        ):
            for item in self.tree_history.get_children():
                self.tree_history.delete(item)
            self._rendered_records = 0
        for row_index in range(self._rendered_records, len(history)):
            record = history[row_index]
            values = [record.time.strftime("%d.%m.%Y"), record.time.strftime("%H:%M:%S")]
            values.extend(
                "" if record.values.get(mac) is None else f"{record.values[mac]:.1f} °C"
                for mac in self.selected_macs
            )
            values.extend(
                "" if record.pressures.get(serial) is None else f"{record.pressures[serial]:.4f} mbar"
                for serial in self.selected_pressure_ids
            )
            self.tree_history.insert(
                "", "end", values=values,
                tags=("row_odd" if row_index % 2 else "row_even",),
            )
        if len(history) != self._rendered_records:
            rows = self.tree_history.get_children()
            if rows:
                self.tree_history.see(rows[-1])
        self._rendered_records = len(history)
        self._last_record = history[-1] if history else None

        for item in self.tree_live.get_children():
            self.tree_live.delete(item)
        self.tree_live.insert("", "end", values=live_values)
        self.connection_label.configure(text=connection_text)
        self.counters_label.configure(text=counters_text)

    def scroll_both(self, *args) -> None:
        self.tree_history.xview(*args)
        self.tree_live.xview(*args)
        self.header_canvas.xview(*args)

    def update_scrollbar(self, first: float, last: float) -> None:
        first_fraction = float(first)
        last_fraction = float(last)
        self.scrollbar_x.set(str(first_fraction), str(last_fraction))
        self.header_canvas.xview_moveto(first_fraction)

