"""Command for restoring a suspended account."""

from dataclasses import dataclass
from typing import Optional
import uuid


@dataclass(frozen=True)
class RestoreAccountCommand:
    actor_id: uuid.UUID
    target_user_id: uuid.UUID
    reason: Optional[str] = None


__all__ = ["RestoreAccountCommand"]
