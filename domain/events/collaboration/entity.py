"""Collaborator entity — grants role-based access to an event."""

import uuid
from dataclasses import dataclass, field
from datetime import datetime

from domain.events._shared.utils import utc_now
from domain.events.collaboration.errors import (
    CannotInviteOwner,
    CannotInviteSelf,
    InvalidCollaborator,
)
from domain.events.collaboration.value_objects import CollaboratorRole
from domain.events.shared.utils import utc_now


@dataclass
class Collaborator:
    """A user granted access to an event workspace."""

    id: uuid.UUID
    event_id: uuid.UUID
    user_id: uuid.UUID
    role: CollaboratorRole
    invited_by_id: uuid.UUID
    vendor_profile_id: uuid.UUID | None = None
    is_active: bool = True
    removed_at: datetime | None = None
    created_at: datetime = field(default_factory=utc_now)
    updated_at: datetime = field(default_factory=utc_now)

    def __post_init__(self) -> None:
        self._validate_role(self.role)

    def change_role(self, new_role: CollaboratorRole) -> None:
        """Change the collaborator's role."""
        self._validate_role(new_role)
        self.role = new_role
        self.updated_at = utc_now()

    def remove(self) -> None:
        """Soft-delete this collaborator."""
        self.is_active = False
        self.removed_at = utc_now()
        self.updated_at = utc_now()

    def reactivate(self) -> None:
        """Reactivate a removed collaborator."""
        self.is_active = True
        self.removed_at = None
        self.updated_at = utc_now()

    @staticmethod
    def validate_cannot_invite_self(
        invitee_id: uuid.UUID, inviter_id: uuid.UUID
    ) -> None:
        """Raise if the inviter is trying to invite themselves."""
        if invitee_id == inviter_id:
            raise CannotInviteSelf("You cannot invite yourself as a collaborator.")

    @staticmethod
    def validate_cannot_invite_owner(
        invitee_id: uuid.UUID, owner_id: uuid.UUID
    ) -> None:
        """Raise if trying to invite the event owner."""
        if invitee_id == owner_id:
            raise CannotInviteOwner("This user is already the event owner.")

    @staticmethod
    def _validate_role(role: CollaboratorRole) -> None:
        if not isinstance(role, CollaboratorRole):
            raise InvalidCollaborator(f"Invalid collaborator role: {role}")
