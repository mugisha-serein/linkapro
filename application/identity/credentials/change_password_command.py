"""Command for changing an authenticated account password."""

import uuid
from dataclasses import dataclass, field

from domain.identity.credentials import PlainPassword


@dataclass(frozen=True)
class ChangePasswordCommand:
    user_id: uuid.UUID
    current_password: PlainPassword = field(repr=False)
    new_password: PlainPassword = field(repr=False)


__all__ = ["ChangePasswordCommand"]
