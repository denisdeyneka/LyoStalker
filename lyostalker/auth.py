"""Prototype authentication for the initial administrator account."""

from dataclasses import dataclass


@dataclass(frozen=True)
class AuthenticatedUser:
    user_id: str
    first_name: str
    last_name: str
    role: str

    @property
    def display_name(self) -> str:
        return f"{self.first_name} {self.last_name}"
