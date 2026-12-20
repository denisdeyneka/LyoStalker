"""SQLite storage for cycle metadata and time rows."""

import json
import sqlite3
from datetime import datetime
from pathlib import Path


class CycleRows:
    """Reiterable view of stored samples without loading the whole cycle."""

    def __init__(self, store, cycle_id):
        self.store = store
        self.cycle_id = cycle_id

    def __len__(self):
        return self.store.db.execute("SELECT COUNT(*) FROM samples WHERE cycle_id=?", (self.cycle_id,)).fetchone()[0]

    def __iter__(self):
        return self.store.iter_rows(self.cycle_id)


class HistoryStore:
    def __init__(self, directory: Path):
        directory.mkdir(parents=True, exist_ok=True)
        self.directory = directory
        self.db = sqlite3.connect(directory / "history.sqlite3")
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.execute("PRAGMA foreign_keys=ON")
        version = self.db.execute("PRAGMA user_version").fetchone()[0]
        if version > 1:
            raise RuntimeError("Unsupported history database version")
        if version == 0:
            with self.db:
                self.db.executescript("""
                    CREATE TABLE cycles (
                        id TEXT PRIMARY KEY, started TEXT NOT NULL, finished TEXT,
                        status TEXT NOT NULL, metadata TEXT NOT NULL
                    );
                    CREATE INDEX cycles_started ON cycles(started DESC);
                    CREATE TABLE samples (
                        cycle_id TEXT NOT NULL REFERENCES cycles(id),
                        time TEXT NOT NULL, values_json TEXT NOT NULL,
                        pressures_json TEXT NOT NULL, PRIMARY KEY(cycle_id, time)
                    );
                    CREATE TABLE gaps (
                        cycle_id TEXT NOT NULL REFERENCES cycles(id),
                        resumed TEXT NOT NULL, PRIMARY KEY(cycle_id, resumed)
                    );
                    PRAGMA user_version=1;
                """)

    def create(self, cycle: dict) -> None:
        with self.db:
            self.db.execute("INSERT INTO cycles VALUES(?,?,?,?,?)", (
                cycle["metadata"]["cycle_id"], cycle["started_at"],
                cycle.get("finished_at"), "completed" if cycle.get("finished_at") else "active",
                json.dumps({k: v for k, v in cycle.items() if k != "records"}, ensure_ascii=False),
            ))

    def append(self, cycle_id: str, record) -> None:
        with self.db:
            self.db.execute("INSERT INTO samples VALUES(?,?,?,?)", (
                cycle_id, record.time.isoformat(timespec="seconds"),
                json.dumps(record.values), json.dumps(record.pressures),
            ))

    def finish(self, cycle_id: str, finished: str) -> None:
        with self.db:
            self.db.execute("UPDATE cycles SET status='completed', finished=? WHERE id=?", (finished, cycle_id))

    def active_cycles(self) -> list[str]:
        return [r[0] for r in self.db.execute("SELECT id FROM cycles WHERE status='active' ORDER BY started DESC")]

    def allocate_cycle_id(self) -> str:
        year = datetime.now().year
        prefix = f"LYO-{year}-"
        ids = self.db.execute("SELECT id FROM cycles WHERE id LIKE ?", (prefix + "%",))
        number = max((int(r[0][len(prefix):]) for r in ids if r[0][len(prefix):].isdigit()), default=0)
        return f"{prefix}{number + 1:06d}"

    def save_cycle(self, cycle: dict) -> None:
        cycle_id = cycle["metadata"]["cycle_id"]
        if not self.db.execute("SELECT 1 FROM cycles WHERE id=?", (cycle_id,)).fetchone():
            self.create(cycle)
        elif cycle.get("finished_at"):
            self.finish(cycle_id, cycle["finished_at"])

    def delete_cycle(self, cycle_id: str) -> None:
        # Only used to roll back a failed start before any samples exist.
        with self.db:
            self.db.execute("DELETE FROM cycles WHERE id=? AND status='active' AND NOT EXISTS (SELECT 1 FROM samples WHERE cycle_id=?)", (cycle_id, cycle_id))

    def list_cycles(self) -> list[tuple]:
        return self.db.execute("SELECT id, started, finished, status, metadata FROM cycles ORDER BY started DESC").fetchall()

    def details(self, cycle_id: str) -> dict:
        row = self.db.execute("SELECT metadata, finished, status FROM cycles WHERE id=?", (cycle_id,)).fetchone()
        if row is None:
            raise KeyError(cycle_id)
        data = json.loads(row[0])
        data["finished_at"] = row[1]
        data["status"] = row[2]
        data["resumed_at"] = [r[0] for r in self.db.execute(
            "SELECT resumed FROM gaps WHERE cycle_id=? ORDER BY resumed", (cycle_id,)
        )]
        return data

    def rows(self, cycle_id: str, limit: int = -1, offset: int = 0) -> list[dict]:
        rows = self.db.execute(
            "SELECT time, values_json, pressures_json FROM samples WHERE cycle_id=? ORDER BY time LIMIT ? OFFSET ?",
            (cycle_id, limit, offset),
        )
        return [{"time": t, "values": json.loads(v), "pressures": json.loads(p)} for t, v, p in rows]

    def iter_rows(self, cycle_id: str):
        last = ""
        end = self.db.execute("SELECT MAX(time) FROM samples WHERE cycle_id=?", (cycle_id,)).fetchone()[0]
        if end is None:
            return
        while True:
            page = self.db.execute(
                "SELECT time, values_json, pressures_json FROM samples "
                "WHERE cycle_id=? AND time>? AND time<=? ORDER BY time LIMIT 1000",
                (cycle_id, last, end),
            ).fetchall()
            if not page:
                return
            for stamp, values, pressures in page:
                yield {"time": stamp, "values": json.loads(values), "pressures": json.loads(pressures)}
            last = page[-1][0]

    def resume(self, cycle_id: str, when: str) -> None:
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO gaps VALUES(?,?)", (cycle_id, when))

    def import_json(self, path: Path) -> None:
        if self.contains(path.stem.removeprefix("cycle_")):
            return
        data = json.loads(path.read_text(encoding="utf-8"))
        metadata = data["metadata"]
        # Early exports used a timestamp filename and had no cycle ID.
        cycle_id = metadata.get("cycle_id") or f"legacy-{path.stem.removeprefix('cycle_')}"
        metadata["cycle_id"] = cycle_id
        if not data.get("series") and metadata.get("batch"):
            data["series"] = [{
                "record_id": f"{cycle_id}-series-1",
                "cycle_id": cycle_id,
                "batch": metadata["batch"],
                "quantity": metadata.get("quantity", ""),
            }]
        for registrar in data.get("registrars", []):
            registrar.pop("rssi", None)
            registrar.pop("manufacturer_data", None)
        if self.db.execute("SELECT 1 FROM cycles WHERE id=?", (cycle_id,)).fetchone():
            return
        # One transaction covers metadata and all samples.
        with self.db:
            self.db.execute("INSERT INTO cycles VALUES(?,?,?,?,?)", (
                cycle_id, data["started_at"], data.get("finished_at"),
                "completed" if data.get("finished_at") else "active",
                json.dumps({k: v for k, v in data.items() if k != "records"}, ensure_ascii=False),
            ))
            self.db.executemany("INSERT INTO samples VALUES(?,?,?,?)", (
                (cycle_id, r["time"], json.dumps(r.get("values", {})), json.dumps(r.get("pressures", {})))
                for r in data.get("records", [])
            ))

    def contains(self, cycle_id: str) -> bool:
        return self.db.execute("SELECT 1 FROM cycles WHERE id=?", (cycle_id,)).fetchone() is not None

    def close(self) -> None:
        self.db.close()
