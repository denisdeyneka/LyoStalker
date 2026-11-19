import tkinter as tk
from tkinter import ttk, messagebox
import serial
import threading
import queue
import json
import time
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

SCAN_DURATION = 12

ADD_COLUMN = "add_logger"


# ==========================================================
# СОСТОЯНИЕ
# ==========================================================

data_queue = queue.Queue()

devices = {}
history = []

selected_macs = []
selection_vars = {}

current_record_time = None

esp32_status = "Запуск"
com_status = "Відключено"

running = True
serial_thread_started = False

scan_active = False
scan_started = 0
scan_timer = None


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

    return (
        f"{device_id}\n"
        f"{status}\n"
        f"{rssi_text}\n"
        f"{voltage_text}"
    )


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

    show_page(scan_page)

    scan_progress.start(12)

    scan_title.config(
        text="Пошук BLE-регістраторів..."
    )

    scan_info.config(
        text="Увімкніть регістратори та зачекайте"
    )

    scan_count.config(
        text=f"Знайдено: {len(devices)}"
    )

    scan_tick()


def scan_tick():

    global scan_active
    global scan_timer

    if not scan_active:
        return

    process_queue()

    scan_count.config(
        text=f"Знайдено регістраторів: {len(devices)}"
    )

    elapsed = time.monotonic() - scan_started

    remaining = max(
        0,
        SCAN_DURATION - elapsed
    )

    scan_info.config(
        text=f"Пошук триває... залишилось {remaining:.0f} с"
    )

    if elapsed >= SCAN_DURATION:

        scan_active = False

        scan_progress.stop()

        show_selection_page()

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


def build_selection_list():

    # Удаляем старые элементы

    for widget in selection_list_frame.winfo_children():
        widget.destroy()

    # Заголовки

    header = ttk.Frame(selection_list_frame)

    header.pack(
        fill="x",
        pady=(0, 5)
    )

    ttk.Label(
        header,
        text="Обрати",
        width=8,
        font=("Arial", 11, "bold")
    ).pack(side="left")

    ttk.Label(
        header,
        text="Регістратор",
        width=24,
        font=("Arial", 11, "bold")
    ).pack(side="left")

    ttk.Label(
        header,
        text="Температура",
        width=18,
        font=("Arial", 11, "bold")
    ).pack(side="left")

    ttk.Label(
        header,
        text="Сигнал",
        width=16,
        font=("Arial", 11, "bold")
    ).pack(side="left")

    ttk.Label(
        header,
        text="Батарея",
        width=16,
        font=("Arial", 11, "bold")
    ).pack(side="left")

    ttk.Label(
        header,
        text="Статус",
        font=("Arial", 11, "bold")
    ).pack(side="left")


    # Сортировка по ID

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
            width=24,
            font=("Arial", 11)
        ).pack(side="left")

        # Температура

        temperature = device["temperature"]

        if temperature is None:
            temperature_text = "—"
        else:
            temperature_text = f"{temperature:.1f} °C"

        ttk.Label(
            row,
            text=temperature_text,
            width=18
        ).pack(side="left")

        # RSSI

        rssi = device["rssi"]

        if rssi is None:
            rssi_text = "—"
        else:
            rssi_text = f"{rssi} dBm"

        ttk.Label(
            row,
            text=rssi_text,
            width=16
        ).pack(side="left")

        # Батарея

        voltage = device["voltage"]

        if voltage is None:
            voltage_text = "—"
        else:
            voltage_text = f"{voltage:.2f} V"

        ttk.Label(
            row,
            text=voltage_text,
            width=16
        ).pack(side="left")

        # Статус

        ttk.Label(
            row,
            text=get_sensor_status(mac)
        ).pack(side="left")


    selection_count_label.config(
        text=f"Виявлено регістраторів: {len(devices)}"
    )


def confirm_selection():

    global selected_macs
    global current_record_time

    selected_macs = []

    for mac, variable in selection_vars.items():

        if variable.get():
            selected_macs.append(mac)

    if not selected_macs:

        messagebox.showwarning(
            "Вибір регістраторів",
            "Оберіть хоча б один регістратор."
        )

        return

    # Сброс истории при первом переходе
    # в мониторинг после выбора

    history.clear()

    current_record_time = None

    show_page(monitor_page)

    refresh_history_table()
    refresh_live_table()

    update_interface()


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

    return ["time"] + selected_macs + [ADD_COLUMN]


# ==========================================================
# ОСНОВНАЯ ТАБЛИЦА ИСТОРИИ
# ==========================================================

def refresh_history_table():

    if not selected_macs:
        return

    columns = get_columns()

    tree_history["columns"] = columns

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
            width=175,
            minwidth=175,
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

    for record in history:

        values = [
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
            values=values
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
        "time",
        width=100,
        minwidth=100,
        stretch=False,
        anchor="center"
    )

    for mac in selected_macs:

        tree_live.column(
            mac,
            width=175,
            minwidth=175,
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


def update_scrollbar(first, last):

    scrollbar_x.set(first, last)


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
    font=("Arial", 12, "bold"),
    padding=(5, 14)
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
scan_page = ttk.Frame(root)
selection_page = ttk.Frame(root)
monitor_page = ttk.Frame(root)

pages = [
    welcome_page,
    scan_page,
    selection_page,
    monitor_page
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
    text="ВИЯВИТИ РЕГІСТРАТОРИ",
    style="Large.TButton",
    command=start_scan
)

discover_button.pack(
    ipadx=30,
    ipady=10
)


# ==========================================================
# ЭКРАН ПОИСКА
# ==========================================================

scan_center = ttk.Frame(scan_page)

scan_center.place(
    relx=0.5,
    rely=0.5,
    anchor="center"
)

scan_title = ttk.Label(
    scan_center,
    text="Пошук BLE-регістраторів...",
    font=("Arial", 22, "bold")
)

scan_title.pack(
    pady=(0, 15)
)

scan_progress = ttk.Progressbar(
    scan_center,
    mode="indeterminate",
    length=450
)

scan_progress.pack(
    pady=10
)

scan_info = ttk.Label(
    scan_center,
    text="",
    font=("Arial", 14)
)

scan_info.pack(
    pady=10
)

scan_count = ttk.Label(
    scan_center,
    text="Знайдено: 0",
    font=("Arial", 16, "bold")
)

scan_count.pack(
    pady=10
)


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
# ЭКРАН МОНИТОРИНГА
# ==========================================================

top_frame = ttk.Frame(monitor_page)

top_frame.pack(
    fill="x",
    padx=12,
    pady=(12, 10)
)


brand_label = ttk.Label(
    top_frame,
    text="ТОВ БІОЛІК ФАРМА",
    font=("Arial", 15, "bold"),
    foreground="#1765B3"
)

brand_label.pack(
    side="left",
    padx=(0, 25)
)


title_frame = ttk.Frame(top_frame)

title_frame.pack(
    side="left",
    fill="x",
    expand=True
)

title_label = ttk.Label(
    title_frame,
    text="LyoStalker",
    font=("Arial", 20, "bold")
)

title_label.pack(
    anchor="w"
)

subtitle_label = ttk.Label(
    title_frame,
    text="Моніторинг температури під час ліофілізації",
    font=("Arial", 12)
)

subtitle_label.pack(
    anchor="w"
)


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
    columns=("time",),
    show="headings"
)

tree_history.heading(
    "time",
    text="Час"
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
    columns=("time",),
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
    command=lambda: placeholder_action(
        "Зупинити вимірювання"
    )
)

stop_button.pack(
    side="left",
    padx=(0, 8)
)


report_button = ttk.Button(
    buttons_frame,
    text="Сформувати звіт",
    style="Action.TButton",
    command=lambda: placeholder_action(
        "Сформувати звіт"
    )
)

report_button.pack(
    side="left",
    padx=8
)


export_button = ttk.Button(
    buttons_frame,
    text="Експорт даних",
    style="Action.TButton",
    command=lambda: placeholder_action(
        "Експорт даних"
    )
)

export_button.pack(
    side="left",
    padx=8
)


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