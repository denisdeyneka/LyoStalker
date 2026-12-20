"""Main measurement screen and its temperature tables."""

import tkinter as tk
import customtkinter as ctk
from tkinter import ttk
from pathlib import Path

from lyostalker.config import APP_VERSION
from lyostalker.ui_theme import COLOR, ELEMENT, FONT_FAMILY, FONT_SIZE
from lyostalker.screens.measurement_columns import (
    DATE_WIDTH, TIME_WIDTH, CHANNEL_WIDTH, MeasurementHeader, configure_table_style,
    temperature_text, pressure_text,
)


PRESSURE_PREFIX = "pressure:"


class MonitorScreen(ttk.Frame):
    DATE_WIDTH = DATE_WIDTH
    TIME_WIDTH = TIME_WIDTH
    LOGGER_WIDTH = CHANNEL_WIDTH
    HEADER_HEIGHT = 76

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
        configure_table_style(self)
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
        self.header_widths: dict[str, int] = {}

        self.top_frame = ttk.Frame(self, style="Monitor.TFrame")
        self.top_frame.pack(fill="x", padx=12, pady=(12, 10))
        self._create_header(project_dir)

        self.history_frame = ttk.Frame(self, style="Monitor.TFrame")
        self.history_frame.pack(fill="both", expand=True, padx=10, pady=5)

        self.tree_history = ttk.Treeview(
            self.history_frame,
            columns=("date", "time"),
            show="",
            style="Measurement.Treeview",
        )
        self.tree_history.tag_configure("row_even", background="#FFFFFF")
        self.tree_history.tag_configure("row_odd", background="#F2F3F5")

        self.header_canvas = MeasurementHeader(self.history_frame)
        self.header_canvas.pack(fill="x", expand=False)
        self.tree_history.pack(fill="both", expand=True)

        self.live_frame = ttk.Frame(self, style="Monitor.TFrame")
        self.live_frame.pack(fill="x", padx=10, pady=(5, 5))
        ttk.Label(self.live_frame, text="Поточні значення", style="Monitor.TLabel",
                  font=(FONT_FAMILY, FONT_SIZE["section"], "bold")).pack(anchor="w", pady=(0, 4))
        self.live_header = MeasurementHeader(self.live_frame)
        self.live_header.pack(fill="x")
        self.tree_live = ttk.Treeview(
            self.live_frame,
            columns=("date", "time"),
            show="",
            height=1,
            style="MeasurementLive.Treeview",
        )
        self.tree_live.pack(fill="x")
        self._configure_columns(["date", "time"])

        self.scrollbar_x = ttk.Scrollbar(self, orient="horizontal", command=self.scroll_both)
        self.scrollbar_x.pack(fill="x", padx=10, pady=(0, 5))
        self.tree_history.configure(xscrollcommand=self.update_scrollbar)

        buttons = ttk.Frame(self, style="Monitor.TFrame")
        buttons.pack(fill="x", padx=10, pady=(5, 8))
        for title, command in (("ГОЛОВНЕ МЕНЮ", on_menu), ("Зупинити вимірювання", on_stop),
                               ("Сформувати проміжний звіт", on_report), ("Експорт даних", on_export)):
            stop = title == "Зупинити вимірювання"
            ctk.CTkButton(buttons, text=title, command=command,
                          fg_color="#C56A13" if stop else COLOR["primary"] if title == "ГОЛОВНЕ МЕНЮ" else COLOR["surface"],
                          hover_color="#A9540C" if stop else COLOR["primary_hover"] if title == "ГОЛОВНЕ МЕНЮ" else COLOR["menu_hover"],
                          text_color=COLOR["surface"] if stop or title == "ГОЛОВНЕ МЕНЮ" else COLOR["primary"],
                          border_width=1, border_color=COLOR["border"], corner_radius=ELEMENT["field_radius"],
                          height=ELEMENT["field_height"], font=(FONT_FAMILY, FONT_SIZE["button"], "bold")
                          ).pack(side="left", padx=(0, 8))

        self.connection_label = ttk.Label(self, text="", anchor="w", style="Monitor.TLabel", font=("Arial", 10))
        self.connection_label.pack(fill="x", padx=12, pady=3)
        self.counters_label = ttk.Label(self, text="", anchor="w", style="Monitor.TLabel", font=("Arial", 10))
        self.counters_label.pack(fill="x", padx=12, pady=(3, 8))

    def _create_header(self, project_dir: Path) -> None:
        logo_path = project_dir / "img" / "BLF_Logo.png"
        try:
            self.company_logo = tk.PhotoImage(file=str(logo_path))
            shrink_factor = max(1, (self.company_logo.width() + 159) // 160)
            if shrink_factor > 1:
                self.company_logo = self.company_logo.subsample(shrink_factor, shrink_factor)
            logo = ttk.Label(self.top_frame, image=self.company_logo, style="Monitor.TLabel")
        except tk.TclError:
            logo = ttk.Label(
                self.top_frame,
                text="БІОЛІК ФАРМА",
                font=("Arial", 15, "bold"),
                foreground=COLOR["primary"],
                background=COLOR["background"],
            )
        self.top_frame.columnconfigure(1, weight=1)
        self.top_frame.columnconfigure(2, minsize=ELEMENT["user_badge_width"] + 24)
        logo.grid(row=0, column=0, sticky="w", padx=(0, 25))
        self.version_label = ttk.Label(
            self.top_frame,
            text=f"LyoStalker v{APP_VERSION}",
            style="Monitor.TLabel",
            font=("Arial", 11, "bold"),
        )
        self.version_label.grid(row=1, column=2, sticky="e", padx=(0, 10), pady=(4, 0))
        self.cycle_info_label = ttk.Label(
            self.top_frame,
            text="ID циклу: —\nПрепарат: —\nПочаток: —",
            style="Monitor.TLabel",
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
        widths = {"date": self.DATE_WIDTH, "time": self.TIME_WIDTH}
        widths.update({mac: self.LOGGER_WIDTH for mac in self.selected_macs})
        widths.update({PRESSURE_PREFIX + serial: self.LOGGER_WIDTH for serial in self.selected_pressure_ids})
        self.header_widths = widths
        for tree in (self.tree_history, self.tree_live):
            for column in columns:
                width = widths.get(column, self.LOGGER_WIDTH)
                tree.column(column, width=width, minwidth=width, stretch=False, anchor="center")

        self.header_canvas.set_headers(dict.fromkeys(columns, ""))

    def render(
        self,
        header_texts: dict[str, str],
        history: list,
        live_values: list[str],
        connection_text: str,
        counters_text: str,
    ) -> None:
        self.header_canvas.set_headers(header_texts)
        self.live_header.set_headers(header_texts)
        if self._rendered_records and self._last_record is not None and (
            self._rendered_records > len(history) or
            history[self._rendered_records - 1] is not self._last_record
        ):
            # The in-memory window may have advanced after reaching its limit.
            previous_index = next((i for i, record in enumerate(history) if record is self._last_record), None)
            if previous_index is not None:
                children = self.tree_history.get_children()
                drop = self._rendered_records - previous_index - 1
                if drop > 0:
                    self.tree_history.delete(*children[:drop])
                self._rendered_records = previous_index + 1
            else:
                self.tree_history.delete(*self.tree_history.get_children())
                self._rendered_records = 0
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
                temperature_text(record.values.get(mac))
                for mac in self.selected_macs
            )
            values.extend(
                pressure_text(record.pressures.get(serial))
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
        self.live_header.xview(*args)

    def update_scrollbar(self, first: float, last: float) -> None:
        first_fraction = float(first)
        last_fraction = float(last)
        self.scrollbar_x.set(str(first_fraction), str(last_fraction))
        self.header_canvas.xview_moveto(first_fraction)
        self.live_header.xview_moveto(first_fraction)
        self.tree_live.xview_moveto(first_fraction)

