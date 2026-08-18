"""Authenticator entity — a registered authentication method/factor."""

import uuid
from dataclasses import dataclass, field
from datetime import datetime

from domain.identity.shared.clock import SystemClock

from .authenticator_type import AuthenticatorType

_system_clock = SystemClock()


@dataclass(frozen=True)
class Authenticator:
    """A registered way a user authenticates (password, TOTP app, recovery
    codes, OAuth provider).

    Follows the ``IdentitySession`` style: frozen, with functional transitions
    that return a new instance. Registration/removal rules live in
    ``AuthenticatorPolicy``; the secret material itself lives in the
    credential value objects (``PasswordHash``, ``TOTPSecret``, OAuth tokens).
    """

    id: uuid.UUID
    user_id: uuid.UUID
    type: AuthenticatorType | str
    is_enabled: bool = True
    created_at: datetime = field(default_factory=_system_clock.now)
    last_used_at: datetime | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "type", AuthenticatorType(self.type))
        if self.created_at.tzinfo is None or self.created_at.utcoffset() is None:
            raise ValueError("created_at must be timezone-aware")
        if self.last_used_at is not None and (
            self.last_used_at.tzinfo is None or self.last_used_at.utcoffset() is None
        ):
            raise ValueError("last_used_at must be timezone-aware")

    def enable(self) -> "Authenticator":
        if self.is_enabled:
            return self
        return Authenticator(
            id=self.id,
            user_id=self.user_id,
            type=self.type,
            is_enabled=True,
            created_at=self.created_at,
            last_used_at=self.last_used_at,
        )

    def disable(self) -> "Authenticator":
        if not self.is_enabled:
            return self
        return Authenticator(
            id=self.id,
            user_id=self.user_id,
            type=self.type,
            is_enabled=False,
            created_at=self.created_at,
            last_used_at=self.last_used_at,
        )

    def mark_used(self, now: datetime) -> "Authenticator":
        if now.tzinfo is None or now.utcoffset() is None:
            raise ValueError("Current time must be timezone-aware")
        return Authenticator(
            id=self.id,
            user_id=self.user_id,
            type=self.type,
            is_enabled=self.is_enabled,
            created_at=self.created_at,
            last_used_at=now,
        )
