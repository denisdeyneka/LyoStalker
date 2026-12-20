"""Small data objects shared by the UI and application controller."""

from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class LoggerDevice:
    mac: str
    device_id: str | None = None
    temperature: float | None = None
    voltage: float | None = None
    rssi: int | None = None
    last_seen: datetime | None = None
    temperature_seen_at: datetime | None = None
    packets: int = 0


@dataclass
class PressureDevice:
    serial_number: str
    product: str = ""
    manufacturer: str = ""
    model: str = ""
    software_version: str = ""
    pressure_mbar: float | None = None
    last_response_at: datetime | None = None
    last_attempt_at: datetime | None = None
    last_valid_at: datetime | None = None
    last_reading_ok: bool = False
    readings: int = 0


@dataclass
class LoggerPlacement:
    in_product: bool = False
    shelf: str = ""
    note: str = ""


@dataclass
class HistoryRecord:
    time: datetime
    values: dict[str, float | None] = field(default_factory=dict)
    pressures: dict[str, float | None] = field(default_factory=dict)


@dataclass
class CycleSeriesDraft:
    """One uncommitted series line in the load form."""

    batch: str
    quantity: int


@dataclass
class CycleDraft:
    """In-memory preparation data; it has no cycle ID until monitoring starts."""

    product: str
    series: list[CycleSeriesDraft] = field(default_factory=list)
    notes: str = ""


@dataclass(frozen=True)
class CycleSeries:
    """Persisted series row linked to its cycle/load record."""

    record_id: str
    cycle_id: str
    batch: str
    quantity: int

    def to_dict(self) -> dict[str, str | int]:
        return {
            "record_id": self.record_id,
            "cycle_id": self.cycle_id,
            "batch": self.batch,
            "quantity": self.quantity,
        }


@dataclass
class CycleMetadata:
    cycle_id: str
    product: str
    notes: str = ""
    started_by_user_id: str | None = None
    started_by_name: str | None = None
    started_by_role: str | None = None

    def to_dict(self) -> dict[str, str]:
        return {
            "cycle_id": self.cycle_id,
            "product": self.product,
            "notes": self.notes,
            "started_by_user_id": self.started_by_user_id or "",
            "started_by_name": self.started_by_name or "",
            "started_by_role": self.started_by_role or "",
        }
