"""Domain events raised by the collaboration aggregate.

All events are immutable (@dataclass(frozen=True)) and represent
real domain state changes.  No events are generated for idempotent
operations that don't change state.

Event naming convention:
  - Collaboration*   = events about the collaboration relationship
  - Collaborator*    = events about the collaborator entity
"""

import uuid
from dataclasses import dataclass
from datetime import datetime


# ── Collaboration lifecycle events ──────────────────────────────────


@dataclass(frozen=True)
class CollaborationActivated:
    """Raised when a new collaboration is created on invitation acceptance.

    This is distinct from CollaborationInvitationAccepted — it represents
    the creation of the ACTIVE collaboration relationship.
    """

    event_id: uuid.UUID
    user_id: uuid.UUID
    role: str
    invited_by_id: uuid.UUID
    collaboration_id: uuid.UUID
    invitation_id: uuid.UUID
    occurred_at: datetime


@dataclass(frozen=True)
class CollaborationReactivated:
    """Raised when a removed collaborator is re-invited/reactivated.

    This is distinct from CollaborationActivated — it represents
    re-activation of a previously removed collaboration.
    """

    event_id: uuid.UUID
    user_id: uuid.UUID
    role: str
    invited_by_id: uuid.UUID
    collaboration_id: uuid.UUID
    occurred_at: datetime


@dataclass(frozen=True)
class CollaborationRemoved:
    """Raised when a collaborator is soft-deleted (removed)."""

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
