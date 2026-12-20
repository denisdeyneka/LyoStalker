"""Shared compact measurement table layout."""

import tkinter as tk
from tkinter import ttk

from lyostalker.ui_theme import COLOR, FONT_FAMILY

DATE_WIDTH = 100
TIME_WIDTH = 84
CHANNEL_WIDTH = 64
HEADER_HEIGHT = 76


def compact_serial(serial: str) -> str:
    if serial == "Серійний номер не визначено":
        return "—"
    return serial if len(serial) <= 6 else "…" + serial[-4:]


def ordered_channels(macs, pressure_ids, placements, label_for):
    temperatures = sorted(macs, key=lambda mac: (
        int(placements.get(mac, {}).get("shelf") or 99)
        if str(placements.get(mac, {}).get("shelf", "")).isdigit() else 99,
        label_for(mac),
    ))
    headers = {"date": "Дата", "time": "Час"}
    for mac in temperatures:
        placement = placements.get(mac, {})
        shelf = placement.get("shelf") or "—"
        location = "В препараті" if placement.get("in_product") else "На полиці"
        headers[mac] = f"{compact_serial(label_for(mac))} · °C\nПолиця {shelf}\n{location}"
    for serial in pressure_ids:
        headers["pressure:" + serial] = f"PCG-750\n{compact_serial(serial)}\nmbar"
    return temperatures, headers


def configure_table_style(widget):
    style = ttk.Style(widget)
    style.configure("Measurement.TFrame", background=COLOR["background"])
    style.configure("Measurement.TLabel", background=COLOR["background"], foreground=COLOR["text"])
    style.configure("Measurement.Treeview", background=COLOR["surface"],
                    fieldbackground=COLOR["surface"], foreground=COLOR["text"], rowheight=30,
                    font=("Arial", 9))
    style.configure("MeasurementLive.Treeview", background=COLOR["surface"],
                    fieldbackground=COLOR["surface"], foreground=COLOR["primary"],
                    font=(FONT_FAMILY, 12, "bold"), rowheight=38)
    style.configure("Measurement.Header.TFrame", background=COLOR["icon_background"])
    style.configure("Measurement.Header.TLabel", background=COLOR["icon_background"],
                    foreground=COLOR["primary"], font=("Arial", 8, "bold"))


def column_width(column):
    return DATE_WIDTH if column == "date" else TIME_WIDTH if column == "time" else CHANNEL_WIDTH


def temperature_text(value):
    return "—" if value is None else f"{value:.1f}"


def pressure_text(value):
    return "—" if value is None else f"{value:.4g}"


class MeasurementHeader(tk.Canvas):
    """The same multiline column headers for monitoring and the menu."""

    def __init__(self, parent):
        super().__init__(parent, height=HEADER_HEIGHT, highlightthickness=0,
                         background=COLOR["icon_background"])
        self.inner = ttk.Frame(self, style="Measurement.Header.TFrame")
        self.window = self.create_window((0, 0), window=self.inner, anchor="nw")
        self.labels = {}
        self.columns = ()

    def set_headers(self, headers):
        columns = tuple(headers)
        if columns == self.columns and headers == getattr(self, "_headers", None):
            return
        self._headers = dict(headers)
        if columns != self.columns:
            for child in self.inner.winfo_children():
                child.destroy()
            self.labels = {}
            for column in columns:
                cell = ttk.Frame(self.inner, width=column_width(column), height=HEADER_HEIGHT,
                                 style="Measurement.Header.TFrame")
                cell.pack(side="left", fill="y")
                cell.pack_propagate(False)
                label = ttk.Label(cell, anchor="center", justify="center",
                                  style="Measurement.Header.TLabel")
                label.pack(fill="both", expand=True)
                self.labels[column] = label
            self.columns = columns
        for column, title in headers.items():
            self.labels[column].configure(text=title)
        width = sum(column_width(column) for column in columns)
        self.itemconfigure(self.window, width=width, height=HEADER_HEIGHT)
        self.configure(scrollregion=(0, 0, width, HEADER_HEIGHT))
