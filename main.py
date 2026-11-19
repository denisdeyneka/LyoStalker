import tkinter as tk
from tkinter import ttk, messagebox
import serial
import threading
import queue
import json
import time
import csv
import html
import os
import webbrowser
from pathlib import Path
from tkinter import filedialog
from datetime import datetime


# ==========================================================
# НАСТРОЙКИ
# ==========================================================

COM_PORT = "COM8"
BAUD_RATE = 115200

OFFLINE_TIMEOUT = 10
GUI_UPDATE_MS = 200

RECORD_INTERVAL = 10
MAX_HISTORY_RECORDS = 8640

APP_VERSION = "0.6.0"
SCAN_DURATION = 10

ADD_COLUMN = "add_logger"


# ==========================================================
# СОСТОЯНИЕ
# ==========================================================

data_queue = queue.Queue()

devices = {}
history = []

selected_macs = []
selection_vars = {}
logger_vars = {}

current_record_time = None
history_header_canvas = None
history_header_inner = None
history_header_window = None
history_header_labels = {}
history_header_columns = ()

esp32_status = "Запуск"
com_status = "Відключено"

running = True
serial_thread_started = False

scan_active = False
scan_started = 0
scan_timer = None

product_vars = {}
process_started_at = None
process_finished_at = None
process_metadata = {}
completed_cycle = None
registrar_metadata = {}
cycle_id_var = None


# ==========================================================
# ДЕКОДИРОВАНИЕ ID
# ==========================================================

def decode_device_id(data):

    if len(data) < 13:
        return None

    prefix = data[6:8].decode(
        "ascii",
        errors="ignore"
    )

    if prefix != "TZ":
        return None

    serial_bytes = data[8:13]

    digits = ""

    for byte in serial_bytes:

        high = (byte >> 4) & 0x0F
        low = byte & 0x0F

        if high > 9 or low > 9:
            return None

        digits += str(high) + str(low)

    return prefix + digits


# ==========================================================
# ДЕКОДИРОВАНИЕ ТЕМПЕРАТУРЫ И НАПРЯЖЕНИЯ
# ==========================================================

def decode_temperature(data):

    if len(data) < 19:
        return None

    low_byte = data[17]
    high_byte = data[18]

    if high_byte == 0xFE:
        return None

    raw = (high_byte << 8) | low_byte

    temperature = (raw & 0x7FFF) / 10.0

    if raw & 0x8000:
        temperature = -temperature

    return temperature


def decode_voltage(data):

    if len(data) < 14:
        return None

    return (data[13] + 200) / 100.0


def decode_packet(hex_string):

    try:
        data = bytes.fromhex(hex_string)

    except ValueError:
        return None, None, None

    device_id = decode_device_id(data)
    temperature = decode_temperature(data)
    voltage = decode_voltage(data)

    return device_id, temperature, voltage


# ==========================================================
# COM-ПОТОК
# ==========================================================

def serial_reader():

    global com_status

    while running:

        ser = None

        try:

            ser = serial.Serial(
                COM_PORT,
                BAUD_RATE,
                timeout=1
            )

            com_status = "Підключено"

            data_queue.put({
                "type": "connection",
                "connected": True
            })

            while running:

                line = ser.readline()

                if not line:
                    continue

                try:

                    message = json.loads(
                        line.decode("utf-8").strip()
                    )

                    data_queue.put(message)

                except (
                    UnicodeDecodeError,
                    json.JSONDecodeError
                ):
                    continue

        except serial.SerialException:

            com_status = "Немає підключення"

            data_queue.put({
                "type": "connection",
                "connected": False
            })

            time.sleep(2)

        except Exception:

            com_status = "Помилка"

            data_queue.put({
                "type": "connection",
                "connected": False
            })

            time.sleep(2)

        finally:

            if ser is not None:

                try:
                    ser.close()

                except Exception:
                    pass


def start_serial_reader():

    global serial_thread_started

    if serial_thread_started:
        return

    serial_thread_started = True

    reader_thread = threading.Thread(
        target=serial_reader,
        daemon=True
    )

    reader_thread.start()


# ==========================================================
# ОБРАБОТКА СООБЩЕНИЙ
# ==========================================================

def process_message(message):

    global esp32_status
    global com_status

    message_type = message.get("type")

    # COM

    if message_type == "connection":

        if message.get("connected"):
            com_status = "Підключено"
        else:
            com_status = "Немає підключення"

        return

    # ESP32

    if message_type == "status":

        event = message.get("event")

        if event == "started":
            esp32_status = "Запущено"

        elif event == "running":
            esp32_status = "Працює"

        return

    # BLE

    if message_type != "advertisement":
        return

    mac = message.get("mac")

    if not mac:
        return

    timestamp = time.time()

    device_id, temperature, voltage = decode_packet(
        message.get("manufacturer_data", "")
    )

    if mac not in devices:

        devices[mac] = {
            "mac": mac,
            "device_id": device_id,
            "temperature": None,
            "voltage": None,
            "rssi": None,
            "last_time": None,
            "last_timestamp": None,
            "packets": 0
        }

    device = devices[mac]

    if device_id is not None:
        device["device_id"] = device_id

    device["rssi"] = message.get("rssi")

    device["last_time"] = datetime.fromtimestamp(
        timestamp
    ).strftime("%H:%M:%S")

    device["last_timestamp"] = timestamp

    device["packets"] += 1

    # Удержание последнего корректного значения

    if temperature is not None:
        device["temperature"] = temperature

    if voltage is not None:
        device["voltage"] = voltage


def process_queue():

    processed = 0

    while True:

        try:
            message = data_queue.get_nowait()

        except queue.Empty:
            break

        process_message(message)

        processed += 1

    return processed


# ==========================================================
# СТАТУС РЕГИСТРАТОРА
# ==========================================================

def get_sensor_status(mac):

    if mac not in devices:
        return "Очікування"

    device = devices[mac]

    timestamp = device["last_timestamp"]

    if timestamp is None:
        return "Очікування"

    if time.time() - timestamp > OFFLINE_TIMEOUT:
        return "Не в мережі"

    return "У мережі"


def sensor_label(mac):

    device = devices.get(mac)

    if device is None:
        return mac[-8:].upper()

    device_id = device["device_id"]

    if device_id:
        return device_id

    return mac[-8:].upper()


def sensor_header(mac):

    device_id = sensor_label(mac)

    status = get_sensor_status(mac)

    device = devices.get(mac, {})

    rssi = device.get("rssi")
    voltage = device.get("voltage")

    if rssi is not None:
        rssi_text = f"RSSI: {rssi} dBm"
    else:
        rssi_text = "RSSI: —"

    if voltage is not None:
        voltage_text = f"Батарея: {voltage:.2f} V"
    else:
        voltage_text = "Батарея: —"

    placement = "У продукті" if registrar_metadata.get(mac, {}).get("in_product") else "   "

    return f"{device_id}\n{rssi_text}\n{voltage_text}\n{placement}"


def allocate_cycle_id():

    counter_path = Path(__file__).resolve().parent / ".lyostalker_cycle_counter.json"
    counter = 0
    try:
        if counter_path.exists():
            counter = int(json.loads(counter_path.read_text(encoding="utf-8")).get("counter", 0))
    except (OSError, ValueError, json.JSONDecodeError, AttributeError):
        counter = 0

    # Restore a safe upper bound from saved cycles if the counter file is lost.
    cycles_dir = Path(__file__).resolve().parent / "cycles"
    if cycles_dir.exists():
        for cycle_file in cycles_dir.glob("cycle_*.json"):
            try:
                saved = json.loads(cycle_file.read_text(encoding="utf-8"))
                saved_id = saved.get("metadata", {}).get("cycle_id", "")
                counter = max(counter, int(saved_id.rsplit("-", 1)[-1]))
            except (OSError, ValueError, json.JSONDecodeError, AttributeError):
                continue

    counter += 1
    temporary_path = counter_path.with_suffix(".tmp")
    temporary_path.write_text(
        json.dumps({"counter": counter}, indent=2),
        encoding="utf-8"
    )
    os.replace(temporary_path, counter_path)
    return f"LYO-{datetime.now():%Y}-{counter:06d}"


def prepare_new_cycle():

    try:
        cycle_id_var.set(allocate_cycle_id())
    except OSError as error:
        messagebox.showerror("ID циклу", f"Не вдалося створити ID циклу: {error}")
        return
    show_page(product_page)


def continue_to_scan():

    product = product_vars["product"].get().strip()
    batch = product_vars["batch"].get().strip()
    if not product or not batch:
        messagebox.showwarning("Інформація про завантаження", "Необхідно обов'язково внести дані про препарат і серію.")
        return

    global process_metadata
    process_metadata = {
        "cycle_id": cycle_id_var.get(),
        "product": product,
        "batch": batch,
        "notes": product_vars["notes"].get().strip(),
    }
    start_scan()


# ==========================================================
# ПОИСК РЕГИСТРАТОРОВ
# ==========================================================

def start_scan():

    global scan_active
    global scan_started
    global scan_timer

    start_serial_reader()

    scan_active = True
    scan_started = time.monotonic()
    devices.clear()
    show_page(selection_page)
    selection_title.config(text="Пошук логерів")
    for widget in selection_list_frame.winfo_children():
        widget.destroy()
    scan_banner.pack(fill="x", padx=30, pady=(8, 0), before=selection_container)
    scan_progress.pack(pady=5)
    scan_progress.start(10)
    scan_count.config(text="Пошук логерів")
    scan_info.config(text=f"Залишилося: {SCAN_DURATION} с")
    scan_back_button.configure(state="disabled")
    rescan_button.configure(state="disabled")
    confirm_button.configure(state="disabled")
    selection_count_label.config(text="Пошук логерів — таблиця поки неактивна")
    build_selection_list(populate=False)

    scan_tick()


def scan_tick():

    global scan_active
    global scan_timer

    if not scan_active:
        return

    process_queue()

    elapsed = time.monotonic() - scan_started

    remaining = max(
        0,
        SCAN_DURATION - elapsed
    )

    scan_info.config(text=f"Залишилося: {remaining:.0f} с")
    scan_count.config(text="Пошук логерів")

    if elapsed >= SCAN_DURATION:

        scan_active = False
        scan_progress.stop()
        scan_banner.pack_forget()
        scan_info.config(text="Пошук завершено")
        selection_title.config(text="Оберіть логери для моніторингу")
        selection_count_label.config(text=f"Пошук завершено · знайдено логерів: {len(devices)}")
        build_selection_list()
        scan_back_button.configure(state="normal")
        rescan_button.configure(state="normal")
        confirm_button.configure(state="normal")

        return

    scan_timer = root.after(
        200,
        scan_tick
    )


# ==========================================================
# ЭКРАН ВЫБОРА
# ==========================================================

def show_selection_page():

    show_page(selection_page)

    build_selection_list()


def build_selection_list(populate=True):

    # Удаляем старые элементы

    for widget in selection_list_frame.winfo_children():
        widget.destroy()

    # Заголовки

    header = ttk.Frame(selection_list_frame)

    header.pack(
        fill="x",
        pady=(0, 5)
    )

    for label, width in [
        ("Обрати", 8), ("ID логера", 18), ("Сигнал", 10),
        ("Батарея", 10), ("Розташування", 20), ("№ полиці", 12),
        ("Нотатка", 28),
    ]:
        ttk.Label(header, text=label, width=width, font=("Arial", 10, "bold")).pack(side="left")


    # Сортировка по ID

    if not populate:
        return

    sorted_macs = sorted(
        devices.keys(),
        key=lambda mac: sensor_label(mac)
    )


    # Строки регистраторов

    for mac in sorted_macs:

        device = devices[mac]

        row = ttk.Frame(selection_list_frame)

        row.pack(
            fill="x",
            pady=3
        )

        # Checkbox

        if mac not in selection_vars:

            selection_vars[mac] = tk.BooleanVar(
                value=True
            )

        checkbox = ttk.Checkbutton(
            row,
            variable=selection_vars[mac]
        )

        checkbox.pack(
            side="left",
            padx=(10, 15)
        )

        # ID

        ttk.Label(
            row,
            text=sensor_label(mac),
            width=18,
            font=("Arial", 11)
        ).pack(side="left")

        rssi = device["rssi"]

        if rssi is None:
            rssi_text = "—"
        else:
            rssi_text = f"{rssi} dBm"

        ttk.Label(
            row,
            text=rssi_text,
            width=10
        ).pack(side="left")

        voltage = device["voltage"]

        if voltage is None:
            voltage_text = "—"
        else:
            voltage_text = f"{voltage:.2f} V"

        ttk.Label(
            row,
            text=voltage_text,
            width=10
        ).pack(side="left")

        if mac not in logger_vars:
            logger_vars[mac] = {
                "location": tk.StringVar(value="Не в продукті"),
                "shelf": tk.StringVar(),
                "note": tk.StringVar(),
            }
        vars_for_logger = logger_vars[mac]
        ttk.Combobox(
            row,
            textvariable=vars_for_logger["location"],
            values=("В продукті", "Не в продукті"),
            state="readonly",
            width=18
        ).pack(side="left", padx=2)
        ttk.Entry(row, textvariable=vars_for_logger["shelf"], width=10).pack(side="left", padx=2)
        ttk.Entry(row, textvariable=vars_for_logger["note"], width=24).pack(side="left", padx=2)


    selection_count_label.config(text=f"Пошук завершено — знайдено логерів: {len(devices)}")


def confirm_selection():

    global selected_macs
    global registrar_metadata

    selected_macs = []

    for mac, variable in selection_vars.items():

        if mac in devices and variable.get():
            selected_macs.append(mac)

    if not selected_macs:

        messagebox.showwarning(
            "Вибір регістраторів",
            "Оберіть хоча б один регістратор."
        )

        return

    registrar_metadata = {}
    for mac in selected_macs:
        vars_for_logger = logger_vars.get(mac, {})
        registrar_metadata[mac] = {
            "in_product": vars_for_logger["location"].get() == "В продукті",
            "shelf": vars_for_logger["shelf"].get().strip(),
            "note": vars_for_logger["note"].get().strip(),
        }

    start_measurement()


def start_measurement():

    global current_record_time
    global process_started_at
    global process_finished_at
    global completed_cycle
    process_started_at = datetime.now()
    process_finished_at = None
    completed_cycle = None
    history.clear()
    current_record_time = None

    monitor_info_label.config(
        text=(
            f"ID циклу: {process_metadata['cycle_id']}\n"
            f"Препарат: {process_metadata['product']} · Серія: {process_metadata['batch']}\n"
            f"Початок: {process_started_at:%d.%m.%Y %H:%M:%S}"
        )
    )

    show_page(monitor_page)
    refresh_history_table()
    refresh_live_table()
    update_interface()


def stop_measurement():

    global process_finished_at
    global completed_cycle

    if process_started_at is None:
        return

    process_finished_at = datetime.now()
    completed_cycle = {
        "metadata": process_metadata.copy(),
        "started_at": process_started_at.isoformat(timespec="seconds"),
        "finished_at": process_finished_at.isoformat(timespec="seconds"),
        "registrars": [
            {
                "mac": mac,
                "label": sensor_label(mac),
                "rssi": devices.get(mac, {}).get("rssi"),
                "voltage": devices.get(mac, {}).get("voltage"),
                **registrar_metadata.get(mac, {}),
            }
            for mac in selected_macs
        ],
        "records": [
            {
                "time": record["time"].isoformat(timespec="seconds"),
                "values": record["values"].copy(),
            }
            for record in history
        ],
    }

    try:
        cycles_dir = Path(__file__).resolve().parent / "cycles"
        cycles_dir.mkdir(exist_ok=True)
        filename = f"cycle_{process_metadata['cycle_id']}.json"
        (cycles_dir / filename).write_text(
            json.dumps(completed_cycle, ensure_ascii=False, indent=2),
            encoding="utf-8"
        )
    except OSError as error:
        messagebox.showwarning(
            "Збереження циклу",
            f"Не вдалося зберегти цикл автоматично: {error}"
        )

    show_completed_cycle()


def cycle_summary_values():

    started = datetime.fromisoformat(completed_cycle["started_at"])
    finished = datetime.fromisoformat(completed_cycle["finished_at"])
    duration = finished - started
    total_seconds = int(duration.total_seconds())
    duration_text = (
        f"{total_seconds // 3600:02d}:"
        f"{(total_seconds % 3600) // 60:02d}:"
        f"{total_seconds % 60:02d}"
    )
    metadata = completed_cycle["metadata"]
    values = [
        ("ID циклу", metadata["cycle_id"]),
        ("Препарат", metadata["product"]),
        ("Серія", metadata["batch"]),
        ("Примітки", metadata.get("notes") or "—"),
        ("Дата початку", started.strftime("%d.%m.%Y")),
        ("Час початку", started.strftime("%H:%M:%S")),
        ("Дата завершення", finished.strftime("%d.%m.%Y")),
        ("Час завершення", finished.strftime("%H:%M:%S")),
        ("Тривалість процесу", duration_text),
        ("Кількість регістраторів", str(len(completed_cycle["registrars"]))),
        ("Кількість записів", str(len(completed_cycle["records"]))),
    ]
    temperatures = [
        value
        for record in completed_cycle["records"]
        for value in record["values"].values()
    ]
    if temperatures:
        values.extend([
            ("Мінімальна температура", f"{min(temperatures):.1f} °C"),
            ("Максимальна температура", f"{max(temperatures):.1f} °C"),
            ("Середня температура", f"{sum(temperatures) / len(temperatures):.1f} °C"),
        ])
    return values


def show_completed_cycle():

    show_page(completed_page)
    for child in summary_content.winfo_children():
        child.destroy()

    ttk.Label(
        summary_content,
        text="ІНФОРМАЦІЯ ПРО ПРОЦЕС",
        font=("Arial", 21, "bold")
    ).pack(pady=(0, 16))

    for label, value in cycle_summary_values():
        row = ttk.Frame(summary_content)
        row.pack(fill="x", pady=3)
        ttk.Label(row, text=label, width=30, font=("Arial", 11, "bold")).pack(side="left")
        ttk.Label(row, text=value, font=("Arial", 12)).pack(side="left", padx=12)


def export_cycle():

    if not completed_cycle:
        messagebox.showinfo("Експорт", "Спочатку зупиніть вимірювання.")
        return
    path = filedialog.asksaveasfilename(
        title="Експорт даних датчиків",
        defaultextension=".csv",
        filetypes=[("CSV", "*.csv")],
        initialfile="lyostalker_data.csv"
    )
    if not path:
        return
    with open(path, "w", newline="", encoding="utf-8-sig") as output:
        writer = csv.writer(output, delimiter=";")
        writer.writerow(["Дата", "Час"] + [r["label"] for r in completed_cycle["registrars"]])
        for record in completed_cycle["records"]:
            timestamp = datetime.fromisoformat(record["time"])
            writer.writerow([
                timestamp.strftime("%d.%m.%Y"), timestamp.strftime("%H:%M:%S")
            ] + [record["values"].get(r["mac"], "") for r in completed_cycle["registrars"]])
    messagebox.showinfo("Експорт", f"Дані збережено у файл:\n{path}")


def generate_report():

    if not completed_cycle:
        messagebox.showinfo("Звіт", "Спочатку зупиніть вимірювання.")
        return
    rows = "".join(
        f"<tr><th>{html.escape(label)}</th><td>{html.escape(value)}</td></tr>"
        for label, value in cycle_summary_values()
    )
    report = (
        "<!doctype html><meta charset='utf-8'><title>LyoStalker — звіт</title>"
        "<style>body{font:16px Arial;max-width:760px;margin:40px auto;color:#222}"
        "h1{color:#1765b3}table{border-collapse:collapse;width:100%}"
        "th,td{padding:10px;border-bottom:1px solid #ddd;text-align:left}</style>"
        "<h1>Звіт про процес ліофілізації</h1><table>" + rows + "</table>"
    )
    report_path = Path(__file__).resolve().parent / "cycles" / "latest_report.html"
    report_path.parent.mkdir(exist_ok=True)
    report_path.write_text(report, encoding="utf-8")
    webbrowser.open(report_path.as_uri())


def show_graphs():

    if not completed_cycle or not completed_cycle["records"]:
        messagebox.showinfo("Графіки", "У цьому циклі немає записів для побудови графіка.")
        return
    window = tk.Toplevel(root)
    window.title("Графік температур")
    window.geometry("1000x600")
    canvas = tk.Canvas(window, background="white")
    canvas.pack(fill="both", expand=True)

    def draw(_event=None):
        canvas.delete("all")
        width, height = canvas.winfo_width(), canvas.winfo_height()
        left, top, right, bottom = 70, 45, width - 30, height - 75
        canvas.create_line(left, top, left, bottom, fill="#555")
        canvas.create_line(left, bottom, right, bottom, fill="#555")
        values = [v for record in completed_cycle["records"] for v in record["values"].values()]
        if not values:
            return
        low, high = min(values), max(values)
        if high == low:
            high += 1
        canvas.create_text(12, top, text=f"{high:.1f}°C", anchor="w")
        canvas.create_text(12, bottom, text=f"{low:.1f}°C", anchor="w")
        colors = ["#1765b3", "#d1495b", "#2a9d8f", "#e9a820", "#7b2cbf", "#577590"]
        records = completed_cycle["records"]
        for index, registrar in enumerate(completed_cycle["registrars"]):
            points = []
            for x_index, record in enumerate(records):
                value = record["values"].get(registrar["mac"])
                if value is not None:
                    x = left + (right - left) * x_index / max(1, len(records) - 1)
                    y = bottom - (bottom - top) * (value - low) / (high - low)
                    points.extend((x, y))
            color = colors[index % len(colors)]
            if len(points) >= 4:
                canvas.create_line(*points, fill=color, width=2)
            canvas.create_text(left + 130 * index, 18, text=registrar["label"], fill=color, anchor="w")

    canvas.bind("<Configure>", draw)


# ==========================================================
# ДОБАВЛЕНИЕ РЕГИСТРАТОРА — ЗАГЛУШКА
# ==========================================================

def add_logger_placeholder():

    messagebox.showinfo(
        "Додати регістратор",
        "Функція пошуку та додавання "
        "регістраторів буде реалізована "
        "у наступній версії."
    )


# ==========================================================
# ВРЕМЯ ЗАПИСИ
# ==========================================================

def get_record_time(now=None):

    if now is None:
        now = datetime.now()

    seconds = (
        now.second // RECORD_INTERVAL
    ) * RECORD_INTERVAL

    return now.replace(
        second=seconds,
        microsecond=0
    )


# ==========================================================
# ПРОВЕРКА ГОТОВНОСТИ ВЫБРАННЫХ ДАТЧИКОВ
# ==========================================================

def all_selected_sensors_ready():

    if not selected_macs:
        return False

    for mac in selected_macs:

        if mac not in devices:
            return False

        if devices[mac]["temperature"] is None:
            return False

    return True


# ==========================================================
# СОЗДАНИЕ СИНХРОННОЙ СТРОКИ
# ==========================================================

def create_snapshot(record_time):

    record = {
        "time": record_time,
        "values": {}
    }

    for mac in selected_macs:

        if mac not in devices:
            continue

        temperature = devices[mac]["temperature"]

        if temperature is not None:
            record["values"][mac] = temperature

    history.append(record)

    while len(history) > MAX_HISTORY_RECORDS:
        history.pop(0)

    refresh_history_table()


def check_record_interval():

    global current_record_time

    if not selected_macs:
        return

    now = datetime.now()

    record_time = get_record_time(now)

    # Первый ряд — после получения данных
    # от каждого выбранного регистратора

    if current_record_time is None:

        if not all_selected_sensors_ready():
            return

        current_record_time = record_time

        create_snapshot(record_time)

        return

    # Дальнейшие записи каждые 10 секунд

    if current_record_time != record_time:

        current_record_time = record_time

        create_snapshot(record_time)


# ==========================================================
# КОЛОНКИ ТАБЛИЦЫ
# ==========================================================

def get_columns():

    return ["date", "time"] + selected_macs + [ADD_COLUMN]


def refresh_history_header():

    global history_header_labels
    global history_header_columns

    columns = tuple(get_columns())
    if columns != history_header_columns:
        for widget in history_header_inner.winfo_children():
            widget.destroy()
        history_header_labels = {}
        widths = {"date": 100, "time": 100, ADD_COLUMN: 190}
        for mac in selected_macs:
            widths[mac] = 205

        for column in columns:
            width = widths[column]
            cell = ttk.Frame(history_header_inner, width=width, height=104)
            cell.pack(side="left", fill="y")
            cell.pack_propagate(False)
            label = ttk.Label(
                cell,
                text="",
                anchor="center",
                justify="center",
                font=("Arial", 10, "bold"),
                padding=(4, 3)
            )
            label.pack(fill="both", expand=True)
            history_header_labels[column] = label

        history_header_columns = columns
        total_width = sum(widths.values())
        history_header_canvas.itemconfigure(
            history_header_window,
            width=total_width,
            height=104
        )
        history_header_canvas.configure(
            scrollregion=(0, 0, total_width, 104)
        )

    texts = {
        "date": "Дата",
        "time": "Час",
        ADD_COLUMN: "＋ Додати регістратор",
    }
    for mac in selected_macs:
        texts[mac] = sensor_header(mac)
    for column, label in history_header_labels.items():
        label.configure(text=texts.get(column, ""))


# ==========================================================
# ОСНОВНАЯ ТАБЛИЦА ИСТОРИИ
# ==========================================================

def refresh_history_table():

    if not selected_macs:
        return

    columns = get_columns()

    tree_history["columns"] = columns
    refresh_history_header()

    tree_history.heading(
        "date",
        text="Дата"
    )

    tree_history.column(
        "date",
        width=100,
        minwidth=100,
        stretch=False,
        anchor="center"
    )

    tree_history.heading(
        "time",
        text="Час"
    )

    tree_history.column(
        "time",
        width=100,
        minwidth=100,
        stretch=False,
        anchor="center"
    )

    for mac in selected_macs:

        tree_history.heading(
            mac,
            text=sensor_header(mac)
        )

        tree_history.column(
            mac,
            width=205,
            minwidth=205,
            stretch=False,
            anchor="center"
        )

    # Колонка добавления

    tree_history.heading(
        ADD_COLUMN,
        text="＋ Додати регістратор",
        command=add_logger_placeholder
    )

    tree_history.column(
        ADD_COLUMN,
        width=190,
        minwidth=190,
        stretch=False,
        anchor="center"
    )

    # Очистка

    for item in tree_history.get_children():
        tree_history.delete(item)

    # Вывод истории

    for row_index, record in enumerate(history):

        values = [
            record["time"].strftime("%d.%m.%Y"),
            record["time"].strftime("%H:%M:%S")
        ]

        for mac in selected_macs:

            temperature = record["values"].get(mac)

            if temperature is None:
                values.append("")
            else:
                values.append(
                    f"{temperature:.1f} °C"
                )

        values.append("")

        tree_history.insert(
            "",
            "end",
            values=values,
            tags=("row_odd" if row_index % 2 else "row_even",)
        )

    # Прокрутка к последней записи

    children = tree_history.get_children()

    if children:
        tree_history.see(children[-1])


# ==========================================================
# ТЕКУЩИЕ ПОКАЗАНИЯ
# ==========================================================

def refresh_live_table():

    if not selected_macs:
        return

    columns = get_columns()

    tree_live["columns"] = columns

    tree_live.column(
        "date",
        width=100,
        minwidth=100,
        stretch=False,
        anchor="center"
    )

    tree_live.column(
        "time",
        width=100,
        minwidth=100,
        stretch=False,
        anchor="center"
    )

    for mac in selected_macs:

        tree_live.column(
            mac,
            width=205,
            minwidth=205,
            stretch=False,
            anchor="center"
        )

    tree_live.column(
        ADD_COLUMN,
        width=190,
        minwidth=190,
        stretch=False,
        anchor="center"
    )

    # Очистка

    for item in tree_live.get_children():
        tree_live.delete(item)

    values = [
        datetime.now().strftime("%d.%m.%Y"),
        datetime.now().strftime("%H:%M:%S")
    ]

    for mac in selected_macs:

        if mac not in devices:

            values.append("Очікування")

            continue

        temperature = devices[mac]["temperature"]

        if temperature is None:

            values.append("Очікування")

        else:

            values.append(
                f"{temperature:.1f} °C"
            )

    values.append("")

    tree_live.insert(
        "",
        "end",
        values=values
    )


# ==========================================================
# ОБНОВЛЕНИЕ ИНТЕРФЕЙСА
# ==========================================================

def update_interface():

    if not running:
        return

    process_queue()

    # История обновляется только в режиме мониторинга

    if selected_macs and monitor_page.winfo_ismapped():

        check_record_interval()

        refresh_history_table()
        refresh_live_table()

        connection_label.config(
            text=(
                f"ESP32: {esp32_status}    "
                f"COM: {com_status}    "
                f"Порт: {COM_PORT}"
            )
        )

        counters_label.config(
            text=(
                f"Регістраторів: {len(selected_macs)}    "
                f"Записів: {len(history)}    "
                f"Інтервал запису: {RECORD_INTERVAL} с"
            )
        )

    root.after(
        GUI_UPDATE_MS,
        update_interface
    )


# ==========================================================
# ГОРИЗОНТАЛЬНАЯ ПРОКРУТКА
# ==========================================================

def scroll_both(*args):

    tree_history.xview(*args)
    tree_live.xview(*args)
    history_header_canvas.xview(*args)


def update_scrollbar(first, last):

    scrollbar_x.set(first, last)
    history_header_canvas.xview_moveto(first)


# ==========================================================
# ПЕРЕКЛЮЧЕНИЕ ЭКРАНОВ
# ==========================================================

def show_page(page):

    for frame in pages:

        frame.pack_forget()

    page.pack(
        fill="both",
        expand=True
    )


# ==========================================================
# ЗАКРЫТИЕ
# ==========================================================

def close_program():

    global running
    global scan_active

    running = False
    scan_active = False

    if scan_timer is not None:

        try:
            root.after_cancel(scan_timer)

        except Exception:
            pass

    root.destroy()


# ==========================================================
# GUI
# ==========================================================

root = tk.Tk()

root.title(
    "LyoStalker — моніторинг ліофілізації"
)

root.geometry("1250x700")

root.minsize(950, 550)

try:
    root.state("zoomed")
except Exception:
    pass


# ==========================================================
# СТИЛИ
# ==========================================================

style = ttk.Style()

try:
    style.theme_use("clam")
except Exception:
    pass

style.configure(
    "Treeview",
    font=("Arial", 12),
    rowheight=32
)

style.configure(
    "Treeview.Heading",
    font=("Arial", 11, "bold"),
    padding=(5, 18)
)

style.configure(
    "Live.Treeview",
    font=("Arial", 17, "bold"),
    foreground="#123B70",
    rowheight=42
)

style.configure(
    "Live.Treeview.Heading",
    font=("Arial", 12, "bold")
)

style.configure(
    "TLabelframe.Label",
    font=("Arial", 13, "bold")
)

style.configure(
    "TLabel",
    font=("Arial", 12)
)

style.configure(
    "Action.TButton",
    font=("Arial", 12),
    padding=(14, 10)
)

style.configure(
    "Large.TButton",
    font=("Arial", 18, "bold"),
    padding=(30, 22)
)


# ==========================================================
# КОНТЕЙНЕРЫ ЭКРАНОВ
# ==========================================================

welcome_page = ttk.Frame(root)
selection_page = ttk.Frame(root)
product_page = ttk.Frame(root)
monitor_page = ttk.Frame(root)
completed_page = ttk.Frame(root)

pages = [
    welcome_page,
    selection_page,
    product_page,
    monitor_page,
    completed_page
]


# ==========================================================
# ЭКРАН ПРИВЕТСТВИЯ
# ==========================================================

welcome_center = ttk.Frame(welcome_page)

welcome_center.place(
    relx=0.5,
    rely=0.5,
    anchor="center"
)

welcome_brand = ttk.Label(
    welcome_center,
    text="ТОВ БІОЛІК ФАРМА",
    font=("Arial", 20, "bold"),
    foreground="#1765B3"
)

welcome_brand.pack(
    pady=(0, 15)
)

welcome_title = ttk.Label(
    welcome_center,
    text="LyoStalker",
    font=("Arial", 32, "bold")
)

welcome_title.pack(
    pady=5
)

welcome_subtitle = ttk.Label(
    welcome_center,
    text="Система моніторингу температури\n"
         "під час ліофілізації",
    font=("Arial", 16),
    justify="center"
)

welcome_subtitle.pack(
    pady=(5, 35)
)

discover_button = ttk.Button(
    welcome_center,
    text="РОЗПОЧАТИ МОНІТОРИНГ",
    style="Large.TButton",
    command=prepare_new_cycle
)

discover_button.pack(
    ipadx=30,
    ipady=10
)


# ==========================================================
# ПЛАШКА ПОИСКА НАД ТАБЛИЦЕЙ ЛОГЕРІВ
# ==========================================================

scan_banner = ttk.Frame(selection_page)

scan_title = ttk.Label(
    scan_banner,
    text="Пошук логерів",
    font=("Arial", 15, "bold")
)

scan_title.pack(pady=(8, 2))

scan_progress = ttk.Progressbar(
    scan_banner,
    mode="indeterminate",
    length=450
)

scan_progress.pack(pady=2)

scan_info = ttk.Label(
    scan_banner,
    text=f"Залишилося: {SCAN_DURATION} с",
    font=("Arial", 12)
)

scan_info.pack(pady=(2, 8))

scan_count = ttk.Label(
    scan_banner,
    text="Пошук логерів",
    font=("Arial", 14, "bold")
)

scan_count.pack(pady=2)


# ==========================================================
# ЭКРАН ВЫБОРА РЕГИСТРАТОРОВ
# ==========================================================

selection_title = ttk.Label(
    selection_page,
    text="Оберіть регістратори для моніторингу",
    font=("Arial", 20, "bold")
)

selection_title.pack(
    pady=(20, 10)
)

selection_count_label = ttk.Label(
    selection_page,
    text="",
    font=("Arial", 13)
)

selection_count_label.pack(
    pady=(0, 10)
)


# Список с прокруткой

selection_container = ttk.Frame(selection_page)

selection_container.pack(
    fill="both",
    expand=True,
    padx=30,
    pady=10
)

selection_canvas = tk.Canvas(
    selection_container,
    highlightthickness=0
)

selection_scrollbar = ttk.Scrollbar(
    selection_container,
    orient="vertical",
    command=selection_canvas.yview
)

selection_list_frame = ttk.Frame(
    selection_canvas
)

selection_list_frame.bind(
    "<Configure>",
    lambda event: selection_canvas.configure(
        scrollregion=selection_canvas.bbox("all")
    )
)

selection_canvas_window = selection_canvas.create_window(
    (0, 0),
    window=selection_list_frame,
    anchor="nw"
)

selection_canvas.configure(
    yscrollcommand=selection_scrollbar.set
)

selection_canvas.pack(
    side="left",
    fill="both",
    expand=True
)

selection_scrollbar.pack(
    side="right",
    fill="y"
)


def resize_selection_frame(event):

    selection_canvas.itemconfigure(
        selection_canvas_window,
        width=event.width
    )


selection_canvas.bind(
    "<Configure>",
    resize_selection_frame
)


# Кнопки выбора

selection_buttons = ttk.Frame(selection_page)

selection_buttons.pack(
    fill="x",
    padx=30,
    pady=(5, 20)
)

scan_back_button = ttk.Button(
    selection_buttons,
    text="Назад",
    command=lambda: show_page(product_page)
)
scan_back_button.pack(side="left")

rescan_button = ttk.Button(
    selection_buttons,
    text="Повторити пошук",
    style="Action.TButton",
    command=start_scan
)

rescan_button.pack(
    side="left"
)

confirm_button = ttk.Button(
    selection_buttons,
    text="Підтвердити вибір",
    style="Action.TButton",
    command=confirm_selection
)

confirm_button.pack(
    side="right"
)

# ==========================================================
# ДАНІ ПРО ПРЕПАРАТ І ЦИКЛ
# ==========================================================

product_center = ttk.Frame(product_page)
product_center.place(relx=0.5, rely=0.5, anchor="center")

ttk.Label(
    product_center,
    text="ІНФОРМАЦІЯ ПРО ЗАВАНТАЖЕННЯ",
    font=("Arial", 21, "bold")
).grid(row=0, column=0, columnspan=2, pady=(0, 22))

cycle_id_var = tk.StringVar(value="")
ttk.Label(product_center, text="ID Циклу", font=("Arial", 12)).grid(
    row=1, column=0, sticky="w", padx=(0, 18), pady=8
)
ttk.Entry(
    product_center, textvariable=cycle_id_var, state="readonly", width=34
).grid(row=1, column=1, sticky="ew", pady=8)

for row_index, (key, label, default) in enumerate([
    ("product", "Препарат", ""),
    ("batch", "Серія", ""),
    ("notes", "Примітки", ""),
], start=1):
    ttk.Label(product_center, text=label, font=("Arial", 12)).grid(
        row=row_index + 1, column=0, sticky="w", padx=(0, 18), pady=8
    )
    variable = tk.StringVar(value=default)
    product_vars[key] = variable
    ttk.Entry(product_center, textvariable=variable, width=34).grid(
        row=row_index + 1, column=1, sticky="ew", pady=8
    )

product_buttons = ttk.Frame(product_center)
product_buttons.grid(row=5, column=0, columnspan=2, sticky="ew", pady=(20, 0))
ttk.Button(
    product_buttons, text="Повернутися", command=lambda: show_page(welcome_page)
).pack(side="left")
ttk.Button(
    product_buttons,
    text="Далі",
    style="Action.TButton",
    command=continue_to_scan
).pack(side="right")


# ==========================================================
# ЗАВЕРШЕНИЙ ЦИКЛ
# ==========================================================

summary_center = ttk.Frame(completed_page)
summary_center.place(relx=0.5, rely=0.46, anchor="center")
summary_content = ttk.Frame(summary_center)
summary_content.pack()

completed_buttons = ttk.Frame(completed_page)
completed_buttons.place(relx=0.5, rely=0.88, anchor="center")
ttk.Button(
    completed_buttons, text="Сформувати звіт", style="Action.TButton",
    command=generate_report
).pack(side="left", padx=6)
ttk.Button(
    completed_buttons, text="Експорт даних датчиків", style="Action.TButton",
    command=export_cycle
).pack(side="left", padx=6)
ttk.Button(
    completed_buttons, text="Графіки", style="Action.TButton",
    command=show_graphs
).pack(side="left", padx=6)
ttk.Button(
    completed_buttons, text="Нове вимірювання", style="Action.TButton",
    command=prepare_new_cycle
).pack(side="left", padx=6)


# ==========================================================
# ЭКРАН МОНИТОРИНГА
# ==========================================================

top_frame = ttk.Frame(monitor_page)

top_frame.pack(
    fill="x",
    padx=12,
    pady=(12, 10)
)


logo_path = Path(__file__).resolve().parent / "img" / "BLF_Logo.png"
try:
    company_logo = tk.PhotoImage(file=str(logo_path))
    shrink_factor = max(1, (company_logo.width() + 159) // 160)
    if shrink_factor > 1:
        company_logo = company_logo.subsample(shrink_factor, shrink_factor)
    logo_label = ttk.Label(top_frame, image=company_logo)
    logo_label.image = company_logo
except tk.TclError:
    logo_label = ttk.Label(
        top_frame, text="БІОЛІК ФАРМА", font=("Arial", 15, "bold"), foreground="#1765B3"
    )
top_frame.columnconfigure(1, weight=1)
logo_label.grid(row=0, column=0, sticky="w", padx=(0, 25))

monitor_info_label = ttk.Label(
    top_frame,
    text="ID циклу: —\nПрепарат: —\nПочаток: —",
    font=("Arial", 12),
    justify="center",
    anchor="center"
)
monitor_info_label.grid(row=0, column=1, sticky="ew")

version_label = ttk.Label(
    top_frame, text=f"LyoStalker v{APP_VERSION}", font=("Arial", 12, "bold")
)
version_label.grid(row=0, column=2, sticky="e", padx=(20, 0))


# ==========================================================
# ОСНОВНАЯ ТАБЛИЦА
# ==========================================================

history_frame = ttk.Frame(monitor_page)

history_frame.pack(
    fill="both",
    expand=True,
    padx=10,
    pady=5
)

tree_history = ttk.Treeview(
    history_frame,
    columns=("date", "time"),
    show=""
)
tree_history.tag_configure("row_even", background="#FFFFFF")
tree_history.tag_configure("row_odd", background="#F2F3F5")

history_header_canvas = tk.Canvas(
    history_frame,
    height=104,
    highlightthickness=0,
    background="#FFFFFF"
)
history_header_inner = ttk.Frame(history_header_canvas)
history_header_window = history_header_canvas.create_window(
    (0, 0), window=history_header_inner, anchor="nw"
)
history_header_canvas.pack(fill="x", expand=False)

tree_history.heading(
    "date",
    text="Дата"
)

tree_history.heading(
    "time",
    text="Час"
)

tree_history.column(
    "date",
    width=100,
    anchor="center"
)

tree_history.column(
    "time",
    width=100,
    anchor="center"
)

tree_history.pack(
    fill="both",
    expand=True
)


# ==========================================================
# ТЕКУЩИЕ ПОКАЗАНИЯ
# ==========================================================

live_frame = ttk.LabelFrame(
    monitor_page,
    text="Поточні значення"
)

live_frame.pack(
    fill="x",
    padx=10,
    pady=(5, 5)
)

tree_live = ttk.Treeview(
    live_frame,
    columns=("date", "time"),
    show="",
    height=1,
    style="Live.Treeview"
)

tree_live.pack(
    fill="x"
)


# ==========================================================
# ГОРИЗОНТАЛЬНАЯ ПРОКРУТКА
# ==========================================================

scrollbar_x = ttk.Scrollbar(
    monitor_page,
    orient="horizontal",
    command=scroll_both
)

scrollbar_x.pack(
    fill="x",
    padx=10,
    pady=(0, 5)
)

tree_history.configure(
    xscrollcommand=update_scrollbar
)

tree_live.configure(
    xscrollcommand=update_scrollbar
)


# ==========================================================
# КНОККИ МОНИТОРИНГА
# ==========================================================

buttons_frame = ttk.Frame(monitor_page)

buttons_frame.pack(
    fill="x",
    padx=10,
    pady=(5, 8)
)


def placeholder_action(button_name):

    messagebox.showinfo(
        button_name,
        "Ця функція буде реалізована "
        "у наступній версії програми."
    )


stop_button = ttk.Button(
    buttons_frame,
    text="Зупинити вимірювання",
    style="Action.TButton",
    command=stop_measurement
)

stop_button.pack(
    side="left",
    padx=(0, 8)
)


report_button = ttk.Button(
    buttons_frame,
    text="Сформувати звіт",
    style="Action.TButton",
    command=generate_report
)
report_button.pack(side="left", padx=8)

export_button = ttk.Button(
    buttons_frame,
    text="Експорт даних",
    style="Action.TButton",
    command=export_cycle
)
export_button.pack(side="left", padx=8)


settings_button = ttk.Button(
    buttons_frame,
    text="Налаштування",
    style="Action.TButton",
    command=lambda: placeholder_action(
        "Налаштування"
    )
)

settings_button.pack(
    side="left",
    padx=8
)


# ==========================================================
# СТАТУС
# ==========================================================

connection_label = ttk.Label(
    monitor_page,
    text="",
    anchor="w",
    font=("Arial", 12)
)

connection_label.pack(
    fill="x",
    padx=12,
    pady=3
)


counters_label = ttk.Label(
    monitor_page,
    text="",
    anchor="w",
    font=("Arial", 12)
)

counters_label.pack(
    fill="x",
    padx=12,
    pady=(3, 8)
)


# ==========================================================
# ЗАПУСК
# ==========================================================

show_page(welcome_page)

root.protocol(
    "WM_DELETE_WINDOW",
    close_program
)

root.mainloop()
