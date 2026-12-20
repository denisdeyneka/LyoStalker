"""Formatting for semicolon-delimited measurement CSV files."""

from decimal import Decimal


def excel_measurement(value: float | int | None) -> str:
    """Use decimal commas for Excel installations with European regional settings."""
    if value is None:
        return ""
    return format(Decimal(str(value)), "f").replace(".", ",")


def measurement_headers(writer, registrars: list[dict], pressure_sensors: list[dict]) -> None:
    """Write five header rows above the timestamped measurement columns."""
    channels = [
        ("Температура", "№ " + str(r.get("label") or r.get("device_id") or "—"),
         str(r.get("shelf") or "—"), "В препараті" if r.get("in_product") else "На полиці", "°C")
        for r in registrars
    ]
    channels.extend(
        ("Тиск", f"№ {s['serial_number']}", "—", "—", "mbar") for s in pressure_sensors
    )
    writer.writerow(["Дата", "Час"] + [c[0] for c in channels])
    for index, label in enumerate(("Ідентифікація датчика", "Полиця", "Розташування щупа", "Одиниця вимірювання"), start=1):
        writer.writerow([label, ""] + [c[index] for c in channels])
