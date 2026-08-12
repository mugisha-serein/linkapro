"""Command for beginning MFA enrollment."""

import uuid
from dataclasses import dataclass


@dataclass(frozen=True)
class EnableTwoFactorCommand:
    user_id: uuid.UUID


__all__ = ["EnableTwoFactorCommand"]
