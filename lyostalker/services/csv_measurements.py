"""Formatting for semicolon-delimited measurement CSV files."""

from decimal import Decimal


def excel_measurement(value: float | int | None) -> str:
    """Use decimal commas for Excel installations with European regional settings."""
    if value is None:
        return ""
    return format(Decimal(str(value)), "f").replace(".", ",")
