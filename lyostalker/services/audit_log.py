"""Central append-only audit journal backed by SQLite and a SHA-256 chain."""

from datetime import datetime, timedelta, timezone
from contextlib import contextmanager
import hashlib
import hmac
import json
import os
from pathlib import Path
import sqlite3
from typing import Any
from uuid import uuid4, uuid5, NAMESPACE_URL

from lyostalker.auth import AuthenticatedUser


_GENESIS = "0" * 64
_PAGE_SIZE = 100


class AuditAccessError(PermissionError):
    """Raised when a non-ADMIN attempts to read or export the journal."""


class AuditIntegrityError(RuntimeError):
    """Raised when a journal write is attempted after chain damage was found."""


class AuditLog:
    def __init__(self, project_dir: Path) -> None:
        self.path = project_dir / "audit_log.sqlite3"
        self.head_path = project_dir / "audit_log.head"
        self.legacy_path = project_dir / "audit_log.jsonl"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._integrity_ok = True
        self._initialize()
        self._integrity_ok, _ = self._verify()
        if self._integrity_ok:
            self._sync_head_checkpoint()
            self._migrate_legacy_jsonl()
            self._integrity_ok, _ = self._verify()

    @contextmanager
    def _connect(self):
        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 10000")
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.execute("PRAGMA journal_mode = WAL")
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS audit_events (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_id TEXT NOT NULL UNIQUE,
                    timestamp_utc TEXT NOT NULL,
                    user_id TEXT,
                    user_name TEXT NOT NULL,
                    user_role TEXT NOT NULL,
                    category TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    description TEXT NOT NULL,
                    object_type TEXT NOT NULL,
                    object_id TEXT,
                    outcome TEXT NOT NULL,
                    details_json TEXT NOT NULL,
                    previous_hash TEXT NOT NULL,
                    event_hash TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_audit_timestamp ON audit_events(timestamp_utc DESC);
                CREATE INDEX IF NOT EXISTS idx_audit_user ON audit_events(user_id, timestamp_utc DESC);
                CREATE INDEX IF NOT EXISTS idx_audit_category ON audit_events(category, timestamp_utc DESC);
                CREATE INDEX IF NOT EXISTS idx_audit_outcome ON audit_events(outcome, timestamp_utc DESC);
                CREATE INDEX IF NOT EXISTS idx_audit_object ON audit_events(object_type, object_id);
                CREATE TABLE IF NOT EXISTS audit_metadata (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                CREATE TRIGGER IF NOT EXISTS audit_events_no_update
                BEFORE UPDATE ON audit_events BEGIN
                    SELECT RAISE(ABORT, 'audit events are append-only');
                END;
                CREATE TRIGGER IF NOT EXISTS audit_events_no_delete
                BEFORE DELETE ON audit_events BEGIN
                    SELECT RAISE(ABORT, 'audit events are append-only');
                END;
                """
            )

    @staticmethod
    def _utc_now() -> str:
        return datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")

    @staticmethod
    def _canonical(payload: dict[str, Any]) -> str:
        return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))

    @classmethod
    def _hash(cls, previous_hash: str, payload: dict[str, Any]) -> str:
        digest = hashlib.sha256((previous_hash + cls._canonical(payload)).encode("utf-8")).hexdigest()
        return digest

    def record(
        self,
        actor: AuthenticatedUser | None,
        *,
        category: str,
        event_type: str,
        description: str,
        object_type: str = "",
        object_id: str | None = None,
        outcome: str = "SUCCESS",
        details: dict[str, Any] | None = None,
        attempted_account: str | None = None,
        timestamp_utc: str | None = None,
        event_id: str | None = None,
        actor_id_override: str | None = None,
        actor_name_override: str | None = None,
        actor_role_override: str | None = None,
    ) -> dict[str, Any]:
        self._integrity_ok, integrity_message = self._verify()
        if not self._integrity_ok:
            raise AuditIntegrityError(f"Ланцюг цілісності аудиторського сліду пошкоджений; нові записи заблоковано. {integrity_message}")
        payload: dict[str, Any] = {
            "event_id": event_id or uuid4().hex,
            "timestamp_utc": timestamp_utc or self._utc_now(),
            "user_id": actor.user_id if actor else actor_id_override,
            "user_name": actor.display_name if actor else actor_name_override or "SYSTEM",
            "user_role": actor.role if actor else actor_role_override or "SYSTEM",
            "category": category,
            "event_type": event_type,
            "description": description,
            "object_type": object_type,
            "object_id": object_id,
            "outcome": outcome,
            "details": details or {},
        }
        if attempted_account:
            payload["details"] = {**payload["details"], "attempted_account": attempted_account}
        details_json = self._canonical(payload.pop("details"))
        hash_payload = {**payload, "details_json": details_json}
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            existing = connection.execute("SELECT * FROM audit_events WHERE event_id=?", (payload["event_id"],)).fetchone()
            if existing:
                return self._as_event(existing)
            previous = connection.execute(
                "SELECT event_hash FROM audit_events ORDER BY seq DESC LIMIT 1"
            ).fetchone()
            previous_hash = previous["event_hash"] if previous else _GENESIS
            event_hash = self._hash(previous_hash, hash_payload)
            cursor = connection.execute(
                """INSERT INTO audit_events (
                    event_id,timestamp_utc,user_id,user_name,user_role,category,event_type,
                    description,object_type,object_id,outcome,details_json,previous_hash,event_hash
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    payload["event_id"], payload["timestamp_utc"], payload["user_id"],
                    payload["user_name"], payload["user_role"], payload["category"],
                    payload["event_type"], payload["description"], payload["object_type"],
                    payload["object_id"], payload["outcome"], details_json, previous_hash, event_hash,
                ),
            )
            seq = cursor.lastrowid
        try:
            if seq is None:
                raise ValueError("Значение отсутствует")
            self._write_head_checkpoint(seq, event_hash)
        except OSError as error:
            self._integrity_ok = False
            raise AuditIntegrityError(f"Подію додано, але контрольну точку цілісності не збережено: {error}") from error
        return {**payload, "details": json.loads(details_json), "previous_hash": previous_hash, "event_hash": event_hash}

    def start_session(self) -> str:
        latest = self._latest_lifecycle()
        previous_cycle_id = None
        if latest and latest["event_type"] == "application_started":
            details = latest["details"]
            self.record(
                None,
                category="SYSTEM",
                event_type="previous_session_unclean",
                description="Виявлено, що попередній сеанс не завершився штатно.",
                object_type="application_session",
                object_id=details.get("session_id"),
                outcome="WARNING",
                details={"previous_session_id": details.get("session_id")},
            )
            previous_cycle_id = self._last_unfinished_cycle_id()
        elif latest:
            previous_cycle_id = latest["details"].get("active_cycle_id")
        if previous_cycle_id:
            self.record(
                None,
                category="SYSTEM",
                event_type="unfinished_cycle_detected",
                description="Після попереднього сеансу виявлено цикл без штатного завершення.",
                object_type="cycle",
                object_id=previous_cycle_id,
                outcome="WARNING",
                details={"cycle_id": previous_cycle_id, "recovery_available": False},
            )
        session_id = uuid4().hex
        self.record(
            None,
            category="SYSTEM",
            event_type="application_started",
            description="Застосунок запущено.",
            object_type="application_session",
            object_id=session_id,
            details={"session_id": session_id},
        )
        return session_id

    def _last_unfinished_cycle_id(self) -> str | None:
        with self._connect() as connection:
            rows = connection.execute(
                """SELECT event_type, object_id FROM audit_events
                WHERE category='CYCLE' ORDER BY seq DESC LIMIT 500"""
            ).fetchall()
        for row in rows:
            if row["event_type"] in {"cycle_completed", "cycle_completion_save_failed"}:
                return None
            if row["event_type"] == "cycle_started":
                return row["object_id"]
        return None

    def end_session(self, session_id: str, *, active_cycle_id: str | None = None) -> None:
        self.record(
            None,
            category="SYSTEM",
            event_type="application_shutdown",
            description=(
                "Застосунок завершено під час активного циклу."
                if active_cycle_id
                else "Застосунок завершено штатно."
            ),
            object_type="application_session",
            object_id=session_id,
            outcome="WARNING" if active_cycle_id else "SUCCESS",
            details={"session_id": session_id, "active_cycle_id": active_cycle_id},
        )

    def _latest_lifecycle(self) -> dict[str, Any] | None:
        with self._connect() as connection:
            row = connection.execute(
                """SELECT * FROM audit_events WHERE category='SYSTEM'
                AND event_type IN ('application_started','application_shutdown') ORDER BY seq DESC LIMIT 1"""
            ).fetchone()
        return self._as_event(row) if row else None

    @staticmethod
    def _as_event(row: sqlite3.Row) -> dict[str, Any]:
        event = dict(row)
        event["details"] = json.loads(event.pop("details_json"))
        return event

    def _verify(self) -> tuple[bool, str]:
        try:
            with self._connect() as connection:
                check = connection.execute("PRAGMA integrity_check").fetchone()[0]
                if check != "ok":
                    return False, f"Перевірка SQLite: {check}"
                rows = connection.execute("SELECT * FROM audit_events ORDER BY seq").fetchall()
            previous_hash = _GENESIS
            expected_seq = 1
            for row in rows:
                event = dict(row)
                if event["seq"] != expected_seq:
                    return False, f"Порушено послідовність записів біля №{expected_seq}."
                if event["previous_hash"] != previous_hash:
                    return False, f"Порушено зв’язок хешів у записі №{expected_seq}."
                hash_payload = {
                    "event_id": event["event_id"],
                    "timestamp_utc": event["timestamp_utc"],
                    "user_id": event["user_id"],
                    "user_name": event["user_name"],
                    "user_role": event["user_role"],
                    "category": event["category"],
                    "event_type": event["event_type"],
                    "description": event["description"],
                    "object_type": event["object_type"],
                    "object_id": event["object_id"],
                    "outcome": event["outcome"],
                    "details_json": event["details_json"],
                }
                expected_hash = self._hash(previous_hash, hash_payload)
                if not hmac.compare_digest(expected_hash, event["event_hash"]):
                    return False, f"Хеш запису №{expected_seq} не збігається."
                previous_hash = expected_hash
                expected_seq += 1
            if self.head_path.exists():
                checkpoint = json.loads(self.head_path.read_text(encoding="utf-8"))
                if checkpoint.get("seq") != expected_seq - 1 or checkpoint.get("event_hash") != previous_hash:
                    return False, "Контрольна точка кінця журналу не збігається; можливе видалення останніх записів."
            elif rows:
                return False, "Відсутня контрольна точка кінця журналу; можливе видалення файлу контролю."
            return True, "Цілісність журналу підтверджена."
        except (OSError, sqlite3.Error, ValueError, TypeError, json.JSONDecodeError) as error:
            return False, f"Не вдалося перевірити журнал: {error}"

    def _sync_head_checkpoint(self) -> None:
        with self._connect() as connection:
            row = connection.execute("SELECT seq,event_hash FROM audit_events ORDER BY seq DESC LIMIT 1").fetchone()
        self._write_head_checkpoint(row["seq"], row["event_hash"]) if row else self._write_head_checkpoint(0, _GENESIS)

    def _write_head_checkpoint(self, seq: int, event_hash: str) -> None:
        temp_path = self.head_path.with_suffix(".tmp")
        temp_path.write_text(json.dumps({"seq": seq, "event_hash": event_hash}), encoding="utf-8")
        os.replace(temp_path, self.head_path)

    def verify_integrity(self, actor: AuthenticatedUser) -> tuple[bool, str]:
        self._require_admin(actor)
        self._integrity_ok, message = self._verify()
        return self._integrity_ok, message

    def check_integrity(self) -> tuple[bool, str]:
        """Internal operational check; returns status only, never journal contents."""
        self._integrity_ok, message = self._verify()
        return self._integrity_ok, message

    def query(
        self,
        actor: AuthenticatedUser,
        filters: dict[str, str] | None = None,
        *,
        offset: int = 0,
        limit: int | None = _PAGE_SIZE,
    ) -> tuple[list[dict[str, Any]], int]:
        self._require_admin(actor)
        filters = filters or {}
        clauses: list[str] = []
        args: list[Any] = []
        start, end = filters.get("start_date", "").strip(), filters.get("end_date", "").strip()
        if start and end and datetime.strptime(start, "%Y-%m-%d").date() > datetime.strptime(end, "%Y-%m-%d").date():
            raise ValueError("Початкова дата не може бути пізніше кінцевої.")
        if start:
            clauses.append("timestamp_utc >= ?")
            args.append(self._date_start(start))
        if end:
            clauses.append("timestamp_utc < ?")
            args.append(self._date_end(end))
        for key, column in (("user_id", "user_id"), ("category", "category"), ("outcome", "outcome")):
            if filters.get(key):
                if key == "user_id" and filters[key] == "__SYSTEM__":
                    clauses.append("user_id IS NULL AND user_role='SYSTEM'")
                else:
                    clauses.append(f"{column} = ?")
                    args.append(filters[key])
        if filters.get("query"):
            query = f"%{filters['query'].strip()}%"
            clauses.append("(description LIKE ? OR object_id LIKE ? OR details_json LIKE ? OR user_name LIKE ?)")
            args.extend([query, query, query, query])
        if filters.get("cycle_id"):
            clauses.append("(object_id LIKE ? OR details_json LIKE ?)")
            value = f"%{filters['cycle_id'].strip()}%"
            args.extend([value, value])
        if filters.get("series"):
            clauses.append("details_json LIKE ?")
            args.append(f"%{filters['series'].strip()}%")
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        with self._connect() as connection:
            total = connection.execute(f"SELECT COUNT(*) FROM audit_events{where}", args).fetchone()[0]
            sql = f"SELECT * FROM audit_events{where} ORDER BY timestamp_utc DESC, seq DESC"
            if limit is not None:
                sql += " LIMIT ? OFFSET ?"
                args.extend([limit, max(0, offset)])
            rows = connection.execute(sql, args).fetchall()
        return [self._as_event(row) for row in rows], total

    def filter_options(self, actor: AuthenticatedUser) -> dict[str, list[str]]:
        self._require_admin(actor)
        with self._connect() as connection:
            categories = [row[0] for row in connection.execute("SELECT DISTINCT category FROM audit_events ORDER BY category")]
            outcomes = [row[0] for row in connection.execute("SELECT DISTINCT outcome FROM audit_events ORDER BY outcome")]
            users = [row[0] for row in connection.execute("SELECT DISTINCT user_id FROM audit_events WHERE user_id IS NOT NULL ORDER BY user_name")]
        return {"categories": categories, "outcomes": outcomes, "users": users}

    def _migrate_legacy_jsonl(self) -> None:
        if not self.legacy_path.exists():
            return
        with self._connect() as connection:
            done = connection.execute("SELECT value FROM audit_metadata WHERE key='legacy_jsonl_imported'").fetchone()
            if done:
                return
        with self.legacy_path.open("r", encoding="utf-8") as source:
            lines = list(source)
        for line_number, line in enumerate(lines, start=1):
            if not line.strip():
                continue
            try:
                old = json.loads(line)
            except json.JSONDecodeError:
                old = {"legacy_line": line.rstrip("\r\n")}
            raw_timestamp = old.get("timestamp")
            timestamp = self._normalize_timestamp(raw_timestamp)
            event_id = uuid5(NAMESPACE_URL, f"lyostalker-legacy:{line_number}:{line.rstrip()}").hex
            action = str(old.get("action", "legacy_event"))
            details = {"legacy_record": old}
            self.record(
                None,
                category="USER_ACCOUNT",
                event_type=action,
                description=f"Перенесений запис попереднього журналу: {action}.",
                object_type="user_account",
                object_id=old.get("target_user_id"),
                outcome="SUCCESS",
                details=details,
                timestamp_utc=timestamp,
                event_id=event_id,
                actor_id_override=old.get("actor_user_id"),
                actor_name_override=old.get("actor_name"),
                actor_role_override=old.get("actor_role") or ("UNKNOWN" if old.get("actor_user_id") else "SYSTEM"),
            )
        with self._connect() as connection:
            connection.execute(
                "INSERT OR REPLACE INTO audit_metadata(key,value) VALUES('legacy_jsonl_imported',?)",
                (datetime.now(timezone.utc).isoformat(),),
            )

    @staticmethod
    def _normalize_timestamp(value: Any) -> str:
        try:
            stamp = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
            if stamp.tzinfo is None:
                stamp = stamp.astimezone()
            return stamp.astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")
        except (TypeError, ValueError):
            return AuditLog._utc_now()

    @staticmethod
    def _date_start(value: str) -> str:
        local_date = datetime.strptime(value, "%Y-%m-%d").astimezone()
        return local_date.astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")

    @staticmethod
    def _date_end(value: str) -> str:
        next_local_date = (datetime.strptime(value, "%Y-%m-%d") + timedelta(days=1)).astimezone()
        return next_local_date.astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")

    @staticmethod
    def _require_admin(actor: AuthenticatedUser) -> None:
        if actor.role != "ADMIN":
            raise AuditAccessError("Перегляд аудиторського сліду доступний лише ADMIN.")
