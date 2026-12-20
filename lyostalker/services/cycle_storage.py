"""Local JSON cycle archive, CSV export and HTML report generation."""

import csv
import html
import json
import os
from datetime import datetime
from pathlib import Path
import webbrowser

from lyostalker.services.csv_measurements import excel_measurement


class CycleStorage:
    def __init__(self, project_dir: Path) -> None:
        self.project_dir = project_dir
        self.cycles_dir = project_dir / "cycles"
        self.counter_path = project_dir / ".lyostalker_cycle_counter.json"

    def allocate_cycle_id(self) -> str:
        counter = 0
        try:
            if self.counter_path.exists():
                saved_counter = json.loads(self.counter_path.read_text(encoding="utf-8"))
                counter = int(saved_counter.get("counter", 0))
        except (OSError, ValueError, json.JSONDecodeError, AttributeError):
            counter = 0

        if self.cycles_dir.exists():
            for cycle_file in self.cycles_dir.glob("cycle_*.json"):
                try:
                    cycle = json.loads(cycle_file.read_text(encoding="utf-8"))
                    cycle_id = cycle.get("metadata", {}).get("cycle_id", "")
                    counter = max(counter, int(cycle_id.rsplit("-", 1)[-1]))
                except (OSError, ValueError, json.JSONDecodeError, AttributeError):
                    continue

        counter += 1
        temporary_path = self.counter_path.with_suffix(".tmp")
        temporary_path.write_text(json.dumps({"counter": counter}, indent=2), encoding="utf-8")
        os.replace(temporary_path, self.counter_path)
        return f"LYO-{datetime.now():%Y}-{counter:06d}"

    def save_cycle(self, cycle: dict) -> Path:
        self.cycles_dir.mkdir(exist_ok=True)
        cycle_id = cycle["metadata"]["cycle_id"]
        path = self.cycles_dir / f"cycle_{cycle_id}.json"
        temporary_path = path.with_suffix(".json.tmp")
        try:
            temporary_path.write_text(json.dumps(cycle, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(temporary_path, path)
        except OSError:
            try:
                temporary_path.unlink(missing_ok=True)
            except OSError:
                pass
            raise
        return path

    def delete_cycle(self, cycle_id: str) -> None:
        """Remove a cycle file created by a start attempt that did not commit."""
        path = self.cycles_dir / f"cycle_{cycle_id}.json"
        path.unlink(missing_ok=True)

    @staticmethod
    def export_csv(cycle: dict, path: str | Path) -> None:
        with open(path, "w", newline="", encoding="utf-8-sig") as output:
            writer = csv.writer(output, delimiter=";")
            registrars = cycle["registrars"]
            pressure_sensors = cycle.get("pressure_sensors", [])
            writer.writerow(
                ["Дата", "Час"]
                + [f"Температура · {logger['label']} (°C)" for logger in registrars]
                + [f"Тиск · {sensor.get('label') or 'PCG-750'} · № {sensor['serial_number']} (mbar)" for sensor in pressure_sensors]
            )
            for record in cycle["records"]:
                timestamp = datetime.fromisoformat(record["time"])
                temperatures = record.get("values", {})
                pressures = record.get("pressures", {})
                writer.writerow(
                    [timestamp.strftime("%d.%m.%Y"), timestamp.strftime("%H:%M:%S")]
                    + [excel_measurement(temperatures.get(logger["mac"])) for logger in registrars]
                    + [excel_measurement(pressures.get(sensor["serial_number"])) for sensor in pressure_sensors]
                )

    def open_html_report(self, cycle: dict, summary: list[tuple[str, str]]) -> Path:
        rows = "".join(
            f"<tr><th>{html.escape(label)}</th><td>{html.escape(value)}</td></tr>"
            for label, value in summary
        )
        title = "Проміжний звіт — моніторинг триває" if cycle.get("snapshot_at") else "Звіт про процес ліофілізації"
        report = (
            "<!doctype html><meta charset='utf-8'><title>LyoStalker — звіт</title>"
            "<style>body{font:16px Arial;max-width:760px;margin:40px auto;color:#222}"
            "h1{color:#1765b3}table{border-collapse:collapse;width:100%}"
            "th,td{padding:10px;border-bottom:1px solid #ddd;text-align:left}</style>"
            f"<h1>{title}</h1><table>" + rows + "</table>"
        )
        self.cycles_dir.mkdir(exist_ok=True)
        suffix = f"_interim_{datetime.now():%Y%m%d_%H%M%S_%f}" if cycle.get("snapshot_at") else ""
        path = self.cycles_dir / f"report_{cycle['metadata']['cycle_id']}{suffix}.html"
        path.write_text(report, encoding="utf-8")
        webbrowser.open(path.as_uri())
        return path

