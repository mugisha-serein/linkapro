"""Commands for the collaboration application module."""

import uuid
from dataclasses import dataclass


@dataclass(frozen=True)
class InviteCollaboratorCommand:
    event_id: uuid.UUID
    actor_id: uuid.UUID
    invitee_id: uuid.UUID
    role: str  # "co_planner" or "vendor_read"
    vendor_profile_id: uuid.UUID | None = None


@dataclass(frozen=True)
class RemoveCollaboratorCommand:
    event_id: uuid.UUID
    actor_id: uuid.UUID
    collaborator_id: uuid.UUID


@dataclass(frozen=True)
class ChangeCollaboratorRoleCommand:
    event_id: uuid.UUID
    actor_id: uuid.UUID
    collaborator_id: uuid.UUID
    new_role: str


@dataclass(frozen=True)
class ReactivateCollaboratorCommand:
    event_id: uuid.UUID
    actor_id: uuid.UUID
    collaborator_id: uuid.UUID
