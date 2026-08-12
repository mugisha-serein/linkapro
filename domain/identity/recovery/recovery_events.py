"""Recovery-domain events."""

import uuid
from dataclasses import dataclass

from domain.identity.credentials import Email
from domain.identity.shared import DomainEvent


@dataclass(frozen=True)
class PasswordResetRequested(DomainEvent):
    user_id: uuid.UUID
    email: Email
    delivery_id: uuid.UUID
