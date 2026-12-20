"""Local account storage and role-safe account operations."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import os
from pathlib import Path
from uuid import uuid4

from lyostalker.auth import AuthenticatedUser


ROLES = ("ADMIN", "OPERATOR", "VIEWER")
_PBKDF2_ITERATIONS = 600_000
_SEED_ID = "prototype-admin-0001"
_SEED_SALT = "3f172c6b5a408b2e77d193f006e2ab84"
_SEED_HASH = "476d83a1600e934c7c4386671f04cf17ddd49e056bbc7cfafe2ad992cbf81276"


@dataclass(frozen=True)
class AccountView:
    user_id: str
    first_name: str
    last_name: str
    role: str
    active: bool
    needs_password: bool

    @property
    def display_name(self) -> str:
        return f"{self.first_name} {self.last_name}"


class AccountError(ValueError):
    """An account action violates application rules."""


@dataclass(frozen=True)
class LoginAttempt:
    user: AuthenticatedUser | None
    status: str
    failed_count: int = 0
    locked_until: str | None = None


class UserAccountService:
    """Own account persistence and validation independently from the UI."""

    def __init__(self, project_dir: Path) -> None:
        self.path = project_dir / "users.json"
        self._records: list[dict] = []
        self._failed_attempt_limit = 5
        self._lockout_seconds = 60
        self._load_or_seed()

    def _load_or_seed(self) -> None:
        if self.path.exists():
            try:
                content = json.loads(self.path.read_text(encoding="utf-8"))
                self._records = content["users"]
                return
            except (OSError, ValueError, KeyError, TypeError) as error:
                raise AccountError(f"Не вдалося прочитати файл облікових записів: {error}") from error
        self._records = [{
            "user_id": _SEED_ID,
            "first_name": "Денис",
            "last_name": "Дейнека",
            "role": "ADMIN",
            "active": True,
            "needs_password": False,
            "salt": _SEED_SALT,
            "password_hash": _SEED_HASH,
            "failed_attempts": [],
            "locked_until": None,
        }]
        self._save()

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = self.path.with_suffix(".tmp")
        temp_path.write_text(
            json.dumps({"users": self._records}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        os.replace(temp_path, self.path)

    @staticmethod
    def _view(record: dict) -> AccountView:
        return AccountView(
            user_id=record["user_id"],
            first_name=record["first_name"],
            last_name=record["last_name"],
            role=record["role"],
            active=record["active"],
            needs_password=record["needs_password"],
        )

    def list_accounts(self) -> list[AccountView]:
        return [self._view(row) for row in self._records if row["role"] in ROLES]

    def login_options(self) -> list[AccountView]:
        return [self._view(row) for row in self._records if row["active"] and row["role"] in ROLES]

    def authenticate(self, user_id: str, password: str) -> AuthenticatedUser | None:
        return self.attempt_login(user_id, password).user

    def account_label(self, user_id: str) -> str | None:
        row = next((item for item in self._records if item["user_id"] == user_id), None)
        return self._view(row).display_name if row else None

    def attempt_login(self, user_id: str, password: str) -> LoginAttempt:
        row = next((item for item in self._records if item["user_id"] == user_id), None)
        if row is None:
            return LoginAttempt(None, "invalid")
        if not row["active"]:
            return LoginAttempt(None, "account_blocked")

        now = datetime.now(timezone.utc)
        locked_until = self._parse_utc(row.get("locked_until"))
        if locked_until and locked_until > now:
            return LoginAttempt(None, "locked", len(row.get("failed_attempts", [])), row["locked_until"])
        if locked_until:
            row["locked_until"] = None
            row["failed_attempts"] = []

        if row["needs_password"] and not password:
            return LoginAttempt(self._authenticated(row), "password_setup")
        salt, expected = row.get("salt"), row.get("password_hash")
        if salt and expected:
            digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), _PBKDF2_ITERATIONS).hex()
            if hmac.compare_digest(digest, expected):
                row["failed_attempts"] = []
                row["locked_until"] = None
                self._save()
                return LoginAttempt(self._authenticated(row), "success")

        window_start = now - timedelta(seconds=self._lockout_seconds)
        attempts = [value for value in row.get("failed_attempts", []) if self._parse_utc(value) and self._parse_utc(value) > window_start]
        attempts.append(now.isoformat(timespec="microseconds").replace("+00:00", "Z"))
        row["failed_attempts"] = attempts
        if len(attempts) >= self._failed_attempt_limit:
            row["locked_until"] = (now + timedelta(seconds=self._lockout_seconds)).isoformat(timespec="microseconds").replace("+00:00", "Z")
            self._save()
            return LoginAttempt(None, "locked_now", len(attempts), row["locked_until"])
        self._save()
        return LoginAttempt(None, "invalid", len(attempts))

    @staticmethod
    def _parse_utc(value: str | None) -> datetime | None:
        if not value:
            return None
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None

    @staticmethod
    def _authenticated(record: dict) -> AuthenticatedUser:
        return AuthenticatedUser(record["user_id"], record["first_name"], record["last_name"], record["role"])

    def needs_password(self, user_id: str) -> bool:
        row = self._by_id(user_id)
        return bool(row["needs_password"])

    def set_initial_password(self, user_id: str, password: str, confirmation: str) -> None:
        self._set_password(user_id, password, confirmation)

    def reset_password(self, user_id: str, actor: AuthenticatedUser) -> None:
        self._assert_admin(actor)
        self._assert_not_current(user_id, actor.user_id)
        row = self._by_id(user_id)
        row.update(salt=None, password_hash=None, needs_password=True)
        self._save()

    def _set_password(self, user_id: str, password: str, confirmation: str) -> None:
        if not 6 <= len(password) <= 10 or not password.isalnum():
            raise AccountError("Пароль має містити від 6 до 10 літер або цифр без пробілів та символів.")
        if password != confirmation:
            raise AccountError("Паролі не збігаються.")
        row = self._by_id(user_id)
        salt = os.urandom(16)
        digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, _PBKDF2_ITERATIONS).hex()
        row.update(salt=salt.hex(), password_hash=digest, needs_password=False)
        self._save()

    def create_account(self, first_name: str, last_name: str, role: str, actor: AuthenticatedUser) -> AccountView:
        self._assert_admin(actor)
        first_name, last_name = self._validate_person(first_name, last_name)
        self._validate_role(role)
        row = {
            "user_id": uuid4().hex,
            "first_name": first_name,
            "last_name": last_name,
            "role": role,
            "active": True,
            "needs_password": True,
            "salt": None,
            "password_hash": None,
            "failed_attempts": [],
            "locked_until": None,
        }
        self._records.append(row)
        self._save()
        return self._view(row)

    def update_account(
        self, user_id: str, first_name: str, last_name: str, role: str, actor: AuthenticatedUser
    ) -> AccountView:
        self._assert_admin(actor)
        self._assert_not_current(user_id, actor.user_id)
        first_name, last_name = self._validate_person(first_name, last_name)
        self._validate_role(role)
        row = self._by_id(user_id)
        if row["active"] and row["role"] == "ADMIN" and role != "ADMIN":
            self._ensure_another_active_admin(user_id)
        row.update(first_name=first_name, last_name=last_name, role=role)
        self._save()
        return self._view(row)

    def set_active(self, user_id: str, active: bool, actor: AuthenticatedUser) -> AccountView:
        self._assert_admin(actor)
        self._assert_not_current(user_id, actor.user_id)
        row = self._by_id(user_id)
        if not active and row["active"] and row["role"] == "ADMIN":
            self._ensure_another_active_admin(user_id)
        row["active"] = active
        self._save()
        return self._view(row)

    def _ensure_another_active_admin(self, excluded_id: str) -> None:
        if not any(row["user_id"] != excluded_id and row["active"] and row["role"] == "ADMIN" for row in self._records):
            raise AccountError("Не можна прибрати останнього активного ADMIN.")

    def _by_id(self, user_id: str) -> dict:
        for row in self._records:
            if row["user_id"] == user_id:
                return row
        raise AccountError("Обліковий запис не знайдено.")

    @staticmethod
    def _assert_not_current(user_id: str, current_user_id: str) -> None:
        if user_id == current_user_id:
            raise AccountError("Не можна змінювати власний обліковий запис під час поточного входу.")

    @staticmethod
    def _assert_admin(actor: AuthenticatedUser) -> None:
        if actor.role != "ADMIN":
            raise AccountError("Керування обліковими записами доступне лише ADMIN.")

    @staticmethod
    def _validate_person(first_name: str, last_name: str) -> tuple[str, str]:
        first_name, last_name = first_name.strip(), last_name.strip()
        if not first_name or not last_name:
            raise AccountError("Вкажіть ім’я та прізвище.")
        return first_name, last_name

    @staticmethod
    def _validate_role(role: str) -> None:
        if role not in ROLES:
            raise AccountError("Невідома роль користувача.")
