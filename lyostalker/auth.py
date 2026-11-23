"""Prototype authentication for the initial administrator account."""

from dataclasses import dataclass
import hashlib
import hmac


@dataclass(frozen=True)
class AuthenticatedUser:
    user_id: str
    first_name: str
    last_name: str
    role: str

    @property
    def display_name(self) -> str:
        return f"{self.first_name} {self.last_name}"


@dataclass(frozen=True)
class _Credential:
    user: AuthenticatedUser
    salt: bytes
    password_hash: bytes


_TEMPORARY_ADMIN = _Credential(
    user=AuthenticatedUser(
        user_id="prototype-admin-0001",
        first_name="Денис",
        last_name="Дейнека",
        role="ADMIN",
    ),
    salt=bytes.fromhex("3f172c6b5a408b2e77d193f006e2ab84"),
    password_hash=bytes.fromhex(
        "476d83a1600e934c7c4386671f04cf17ddd49e056bbc7cfafe2ad992cbf81276"
    ),
)

_PBKDF2_ITERATIONS = 600_000


def available_users() -> tuple[AuthenticatedUser, ...]:
    """Return the users currently available for sign-in in this prototype."""
    return (_TEMPORARY_ADMIN.user,)


def authenticate(display_name: str, password: str) -> AuthenticatedUser | None:
    """Authenticate the temporary administrator without storing its password."""
    if display_name != _TEMPORARY_ADMIN.user.display_name:
        return None

    candidate_hash = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        _TEMPORARY_ADMIN.salt,
        _PBKDF2_ITERATIONS,
    )
    if not hmac.compare_digest(candidate_hash, _TEMPORARY_ADMIN.password_hash):
        return None
    return _TEMPORARY_ADMIN.user
