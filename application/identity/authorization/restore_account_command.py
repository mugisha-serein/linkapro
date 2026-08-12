"""Command for restoring a suspended account."""

import uuid
from dataclasses import dataclass


@dataclass(frozen=True)
class RestoreAccountCommand:
    actor_id: uuid.UUID
    target_user_id: uuid.UUID
    reason: str | None = None


__all__ = ["RestoreAccountCommand"]
