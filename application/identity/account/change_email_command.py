"""Command for changing an account email address."""

import uuid
from dataclasses import dataclass

from domain.identity.credentials import Email, PlainPassword


@dataclass(frozen=True)
class ChangeEmailCommand:
    user_id: uuid.UUID
    new_email: Email
    current_password: PlainPassword | None = None


__all__ = ["ChangeEmailCommand"]
