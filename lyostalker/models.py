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
    packets: int = 0


@dataclass
class LoggerPlacement:
    in_product: bool = False
    shelf: str = ""
    note: str = ""


@dataclass
class HistoryRecord:
    time: datetime
    values: dict[str, float] = field(default_factory=dict)


@dataclass
class CycleDraft:
    """In-memory preparation data; it has no cycle ID until monitoring starts."""

    product: str
    batch: str
    notes: str = ""


@dataclass
class CycleMetadata:
    cycle_id: str
    product: str
    batch: str
    notes: str = ""

    def to_dict(self) -> dict[str, str]:
        return {
            "cycle_id": self.cycle_id,
            "product": self.product,
            "batch": self.batch,
            "notes": self.notes,
        }
