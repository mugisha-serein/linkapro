"""Identity entity — the durable record of who a principal is.

``Identity`` is owned by the ``User`` aggregate. It carries the *mutable*
identifiers (email, optional username) and the email-verification flag, while
``User.id`` remains the immutable identity key. The email address is
explicitly NOT the key: it can change via ``change_email()``, and changing it
reverts the account to unverified (the new address must be re-verified).

The ``User`` aggregate is the only thing that mutates an ``Identity`` — it is
not a standalone aggregate and records its own domain events on ``User``.
"""

import uuid
from dataclasses import dataclass, field
from datetime import datetime

from domain.identity.credentials import Email
from domain.identity.shared.clock import SystemClock

from .username import Username

_system_clock = SystemClock()


def _now_or_system(now: datetime | None) -> datetime:
    return now if now is not None else _system_clock.now()


@dataclass
class Identity:
    user_id: uuid.UUID
    email: Email
    username: Username | str | None = None
    email_verified: bool = False
    created_at: datetime = field(default_factory=_system_clock.now)
    email_changed_at: datetime | None = None
    username_changed_at: datetime | None = None

    def __post_init__(self) -> None:
        if self.username is not None and not isinstance(self.username, Username):
            object.__setattr__(self, "username", Username(self.username))
        self._validate_timezone_aware(self.created_at, "created_at")
        self._validate_timezone_aware(self.email_changed_at, "email_changed_at")
        self._validate_timezone_aware(self.username_changed_at, "username_changed_at")

    @staticmethod
    def _validate_timezone_aware(value: datetime | None, field_name: str) -> None:
        if value is None:
            return
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError(f"{field_name} must be timezone-aware")

    def change_email(self, new_email: Email, *, now: datetime | None = None) -> bool:
        """Replace the mutable email identifier.

        Returns ``True`` when the email actually changed. A change clears the
        verified flag (the new address must be re-verified) and stamps
        ``email_changed_at``.
        """
        if new_email == self.email:
            return False
        occurred_at = _now_or_system(now)
        self.email = new_email
        self.email_verified = False
        self.email_changed_at = occurred_at
        return True

    def verify_email(self) -> None:
        """Mark the current email address as verified."""
        self.email_verified = True

    def set_username(
        self,
        username: Username | str | None,
        *,
        now: datetime | None = None,
    ) -> bool:
        """Set, replace, or clear (``None``) the optional username.

        Returns ``True`` when the username actually changed.
        """
        next_username = (
            None
            if username is None
            else username
            if isinstance(username, Username)
            else Username(username)
        )
        if next_username == self.username:
            return False
        self.username = next_username
        self.username_changed_at = _now_or_system(now)
        return True
