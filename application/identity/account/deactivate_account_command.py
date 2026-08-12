"""Command for deactivating an account."""

import uuid
from dataclasses import dataclass


@dataclass(frozen=True)
class DeactivateUserCommand:
    user_id: uuid.UUID
    actor_id: uuid.UUID | None = None
    reason: str | None = None


__all__ = ["DeactivateUserCommand"]
