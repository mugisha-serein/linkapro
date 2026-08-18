"""Security-event (audit trail) persistence port."""

import uuid
from typing import Protocol

from domain.identity.security import SecurityEvent


class SecurityEventRepository(Protocol):
    """Append-only store of security-relevant identity events.

    Records are immutable observations; the store never updates or deletes
    them. ``append`` must be durable within the caller's transaction (the
    application use cases run inside the identity unit of work).
    """

    def append(self, event: SecurityEvent) -> None: ...

    def list_for_user(
        self, user_id: uuid.UUID, *, limit: int = 50
    ) -> list[SecurityEvent]: ...


__all__ = ["SecurityEventRepository"]
