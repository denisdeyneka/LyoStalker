"""Application settings kept in one place."""

COM_PORT = "COM8"
BAUD_RATE = 115200
APP_VERSION = "0.6.0"

OFFLINE_TIMEOUT_SECONDS = 10
PRESSURE_OFFLINE_TIMEOUT_SECONDS = 30
UI_REFRESH_MS = 200
RECORD_INTERVAL_SECONDS = 10
RECORD_INTERVAL_OPTIONS = {
    "10 сек": 10, "15 сек": 15, "20 сек": 20, "30 сек": 30,
    "1 хв": 60, "5 хв": 300, "15 хв": 900, "30 хв": 1800,
    "1 год": 3600, "1,5 год": 5400, "2 год": 7200,
}
MAX_HISTORY_RECORDS = 8640

