"""Authentication-domain events."""

import uuid
from dataclasses import dataclass

from domain.identity.shared import DomainEvent


@dataclass(frozen=True)
class UserLoggedIn(DomainEvent):
    user_id: uuid.UUID
    auth_token_version: int | None = None
