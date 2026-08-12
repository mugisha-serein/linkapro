"""Command for reactivating an account."""

import uuid
from dataclasses import dataclass


@dataclass(frozen=True)
class ReactivateAccountCommand:
    actor_id: uuid.UUID
    target_user_id: uuid.UUID
    reason: str | None = None


__all__ = ["ReactivateAccountCommand"]
