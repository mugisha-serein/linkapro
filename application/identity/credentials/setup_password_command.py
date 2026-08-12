"""Command for setting up an account password."""

import uuid
from dataclasses import dataclass, field

from domain.identity.credentials import PlainPassword


@dataclass(frozen=True)
class SetupPasswordCommand:
    user_id: uuid.UUID
    plain_password: PlainPassword = field(repr=False)


__all__ = ["SetupPasswordCommand"]
