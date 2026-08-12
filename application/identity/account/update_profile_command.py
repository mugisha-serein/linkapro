"""Command for updating account profile details."""

import uuid
from dataclasses import dataclass


@dataclass(frozen=True)
class UpdateProfileCommand:
    user_id: uuid.UUID
    first_name: str | None = None
    last_name: str | None = None


__all__ = ["UpdateProfileCommand"]
