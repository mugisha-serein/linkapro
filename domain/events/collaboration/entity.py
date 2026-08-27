"""Collaborator entity — grants role-based access to an event.

Ownership is determined by Event.planner_id — it is NEVER a collaboration
role.  A collaboration must NEVER transfer ownership.
"""

import uuid
from dataclasses import dataclass, field
from datetime import datetime

from domain.events.collaboration.errors import (
    CannotInviteOwner,
    CannotInviteSelf,
    InvalidCollaborator,
    OwnershipTransferAttempt,
)
from domain.events.collaboration.value_objects import CollaboratorRole, CollaborationStatus
from domain.events.shared.utils import utc_now


class CollaboratorAlreadyRemoved(Exception):
    """Raised when attempting to remove an already-removed collaborator."""


class CollaboratorAlreadyActive(Exception):
    """Raised when attempting to reactivate an already-active collaborator."""


class CannotModifyInactiveCollaborator(Exception):
    """Raised when attempting to change the role of an inactive collaborator."""


@dataclass
class Collaborator:
    """A user granted access to an event workspace.

    Represents the ACTIVE relationship between a user/vendor and an event.
    A removed collaborator (is_active=False) must immediately lose access.

    Status is derived from is_active/removed_at but can also be queried
    via the ``status`` property which returns a ``CollaborationStatus``
    enum value.
    """

    id: uuid.UUID
    event_id: uuid.UUID
    user_id: uuid.UUID
    role: CollaboratorRole
    invited_by_id: uuid.UUID
    vendor_profile_id: uuid.UUID | None = None
    is_active: bool = True
    removed_at: datetime | None = None
    activated_at: datetime | None = None
    created_at: datetime = field(default_factory=utc_now)
    updated_at: datetime = field(default_factory=utc_now)

    def __post_init__(self) -> None:
        self._validate_role(self.role)

    @property
    def status(self) -> CollaborationStatus:
        """Return the collaboration status as a domain enum.

        Status is derived from is_active/removed_at:
          - ACTIVE: is_active=True, removed_at=None
          - REMOVED: is_active=False, removed_at set
        """
        if self.is_active:
            return CollaborationStatus.ACTIVE
        return CollaborationStatus.REMOVED

    def change_role(self, new_role: CollaboratorRole) -> None:
        """Change the collaborator's role.

        Only allowed for active collaborators.
        """
        if not self.is_active:
            raise CannotModifyInactiveCollaborator(
                "Cannot change the role of an inactive collaborator. "
                "Reactivate them first."
            )
        self._validate_role(new_role)
        self.role = new_role
        self.updated_at = utc_now()

    def remove(self) -> None:
        """Soft-delete this collaborator.

        A removed collaborator must IMMEDIATELY lose access.
        Only allowed for active collaborators (idempotent guard).
        """
        if not self.is_active:
            raise CollaboratorAlreadyRemoved(
                f"Collaborator '{self.user_id}' is already removed."
            )
        now = utc_now()
        self.is_active = False
        self.removed_at = now
        self.updated_at = now

    def reactivate(self, inviter_id: uuid.UUID | None = None) -> None:
        """Reactivate a removed collaborator.

        Only allowed for inactive collaborators (idempotent guard).
        If ``inviter_id`` is provided, records who re-activated them.
        Sets ``activated_at`` to now.
        """
        if self.is_active:
            raise CollaboratorAlreadyActive(
                f"Collaborator '{self.user_id}' is already active."
            )
        now = utc_now()
        self.is_active = True
        self.removed_at = None
        self.activated_at = now
        self.updated_at = now
        if inviter_id is not None:
            self.invited_by_id = inviter_id

    def set_invited_by(self, inviter_id: uuid.UUID) -> None:
        """Record who re-invited this collaborator.

        Called when a previously removed collaborator is re-invited.
        """
        self.invited_by_id = inviter_id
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

    # Roles that attempt to grant ownership — must always be rejected.
    _OWNERSHIP_ROLES: frozenset[str] = frozenset(
        {"owner", "admin", "superuser", "manager"}
    )

    @staticmethod
    def _validate_role(role: CollaboratorRole) -> None:
        if not isinstance(role, CollaboratorRole):
            raise InvalidCollaborator(
                f"Invalid collaborator role: {role}. "
                f"Allowed roles: {', '.join(CollaboratorRole.valid_roles())}"
            )
        # Defence-in-depth: block any role that attempts ownership transfer,
        # even if the enum somehow gets extended.
        if role.value in Collaborator._OWNERSHIP_ROLES:
            raise OwnershipTransferAttempt(
                f"Role '{role.value}' attempts to transfer ownership. "
                "Ownership is determined by Event.planner_id and cannot be "
                "granted through collaboration."
            )
