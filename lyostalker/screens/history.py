"""Read-only cycle archive and storage location settings."""

import csv
import json
import sqlite3
from datetime import datetime
import tkinter as tk
from lyostalker.services.csv_measurements import excel_measurement
from pathlib import Path
from tkinter import ttk, filedialog, messagebox


class StorageSettings(tk.Toplevel):
    def __init__(self, parent, directory, on_move):
        super().__init__(parent)
        self.title("Налаштування сховища")
        self.transient(parent)
        self.path = tk.StringVar(value=str(directory))
        ttk.Label(self, text="Розташування даних").pack(padx=20, pady=12)
        ttk.Entry(self, textvariable=self.path, state="readonly", width=65).pack(padx=20)
        def choose():
            path = filedialog.askdirectory(parent=self)
            if path:
                try:
                    on_move(Path(path))
                    self.path.set(path)
                    messagebox.showinfo("Сховище", "Перенесення завершено.", parent=self)
                except (OSError, RuntimeError, ValueError, sqlite3.Error) as error:
                    messagebox.showerror("Сховище", str(error), parent=self)
        ttk.Button(self, text="Вибрати і перенести", command=choose).pack(pady=12)
        ttk.Button(self, text="Закрити", command=self.destroy).pack(pady=8)


class HistoryWindow(tk.Toplevel):
    PAGE = 200

    def __init__(self, parent, store):
        super().__init__(parent)
        self.title("Архів циклів")
        self.geometry("1050x650")
        self.store = store
        self.cycle_id = None
        self.offset = 0
        self.list = ttk.Treeview(self, columns=("id", "start", "end", "status", "product"), show="headings", height=7)
        for key, label in zip(self.list["columns"], ("ID", "Початок", "Завершення", "Статус", "Препарат")):
            self.list.heading(key, text=label)
        self.list.pack(fill="x", padx=10, pady=8)
        for cid, start, end, status, metadata in store.list_cycles():
            data = json.loads(metadata)
            self.list.insert("", "end", iid=cid, values=(cid, start, end or "", status, data["metadata"].get("product", "")))
        self.list.bind("<<TreeviewSelect>>", self.open_cycle)
        self.info = ttk.Label(self, text="", wraplength=1000, justify="left")
        self.info.pack(fill="x", padx=10)
        self.table = ttk.Treeview(self, show="headings")
        self.table.pack(fill="both", expand=True, padx=10, pady=5)
        bar = ttk.Frame(self)
        bar.pack(fill="x", padx=10, pady=8)
        for title, action in (("Назад", lambda: self.page(-self.PAGE)), ("Далі", lambda: self.page(self.PAGE)),
                              ("Графік", self.graph), ("CSV", lambda: self.export(False)),
                              ("JSON", lambda: self.export(True)), ("Закрити", self.destroy)):
            ttk.Button(bar, text=title, command=action).pack(side="left", padx=4)

    def open_cycle(self, _event=None):
        selection = self.list.selection()
        if not selection:
            return
        self.cycle_id = selection[0]
        self.offset = 0
        self.data = self.store.details(self.cycle_id)
        self.channels = [r["mac"] for r in self.data.get("registrars", [])]
        self.channels += [r["serial_number"] for r in self.data.get("pressure_sensors", [])]
        self.info.configure(text=json.dumps({k: self.data.get(k) for k in ("metadata", "series", "registrars", "pressure_sensors")}, ensure_ascii=False))
        self.page(0)

    def page(self, delta):
        if not self.cycle_id:
            return
        offset = max(0, self.offset + delta)
        rows = self.store.rows(self.cycle_id, self.PAGE, offset)
        if not rows and offset:
            return
        self.offset = offset
        self.table.delete(*self.table.get_children())
        columns = ["time"] + list(dict.fromkeys(self.channels))
        self.table.configure(columns=columns)
        for col in columns:
            self.table.heading(col, text=col)
            self.table.column(col, width=130)
        for row in rows:
            values = {**row["values"], **row["pressures"]}
            self.table.insert("", "end", values=[row["time"]] + [values.get(c) for c in columns[1:]])

    def export(self, as_json):
        if not self.cycle_id:
            return
        path = filedialog.asksaveasfilename(parent=self, defaultextension=".json" if as_json else ".csv")
        if not path:
            return
        try:
            if as_json:
                with open(path, "w", encoding="utf-8") as f:
                    f.write(json.dumps(self.data, ensure_ascii=False)[:-1] + ', "records": [')
                    for index, row in enumerate(self.store.iter_rows(self.cycle_id)):
                        if index:
                            f.write(",")
                        f.write(json.dumps(row, ensure_ascii=False))
                    f.write("]}")
            else:
                with open(path, "w", newline="", encoding="utf-8-sig") as f:
                    writer = csv.writer(f, delimiter=";")
                    labels = {r["mac"]: f"Температура · {r.get('label') or r['mac']} (°C)"
                              for r in self.data.get("registrars", [])}
                    labels.update({r["serial_number"]: f"Тиск · PCG-750 № {r['serial_number']} (mbar)"
                                   for r in self.data.get("pressure_sensors", [])})
                    writer.writerow(["Час"] + [labels.get(c, c) for c in self.channels])
                    for row in self.store.iter_rows(self.cycle_id):
                        values = {**row["values"], **row["pressures"]}
                        writer.writerow([row["time"]] + [excel_measurement(values.get(c)) for c in self.channels])
        except OSError as error:
            messagebox.showerror("Експорт", str(error), parent=self)

    def graph(self):
        if not self.cycle_id or not self.channels:
            return
        win = tk.Toplevel(self)
        win.title("Графік каналу")
        selected = tk.StringVar(value=self.channels[0])
        ttk.Combobox(win, values=self.channels, textvariable=selected, state="readonly", width=35).pack()
        canvas = tk.Canvas(win, width=800, height=350, background="white")
        canvas.pack(fill="both", expand=True)
        def draw(_event=None):
            canvas.delete("all")
            points = self.store.rows(self.cycle_id)
            values = [(r["values"].get(selected.get(), r["pressures"].get(selected.get()))) for r in points]
            valid = [v for v in values if v is not None]
            if not valid:
                return
            lo, hi = min(valid), max(valid)
            previous = None
            previous_time = None
            width, height = max(canvas.winfo_width(), 800), max(canvas.winfo_height(), 350)
            for i, value in enumerate(values):
                stamp = datetime.fromisoformat(points[i]["time"])
                if previous_time is not None and (stamp - previous_time).total_seconds() > 10:
                    previous = None
                previous_time = stamp
                if value is None:
                    previous = None
                    continue
                point = (30 + i * (width - 60) / max(1, len(values) - 1),
                         height - 30 - (value - lo) * (height - 60) / (hi - lo or 1))
                if previous:
                    canvas.create_line(*previous, *point, fill="#0C3965")
                previous = point
        selected.trace_add("write", draw)
        win.after(100, draw)
