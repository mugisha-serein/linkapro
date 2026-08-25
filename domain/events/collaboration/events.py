"""Domain events raised by the collaboration aggregate."""

import uuid
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class CollaboratorInvited:
    """Raised when a collaborator is invited to an event."""

    event_id: uuid.UUID
    user_id: uuid.UUID
    role: str
    invited_by_id: uuid.UUID
    occurred_at: datetime


@dataclass(frozen=True)
class CollaboratorRemoved:
    """Raised when a collaborator is soft-deleted."""

    event_id: uuid.UUID
    user_id: uuid.UUID
    removed_by_id: uuid.UUID
    occurred_at: datetime


@dataclass(frozen=True)
class CollaboratorRoleChanged:
    """Raised when a collaborator's role is updated."""

    event_id: uuid.UUID
    user_id: uuid.UUID
    old_role: str
    new_role: str
    occurred_at: datetime
