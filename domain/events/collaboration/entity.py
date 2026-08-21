"""Collaborator entity — grants role-based access to an event."""

import uuid
from dataclasses import dataclass, field
from datetime import datetime

from domain.events.shared.utils import utc_now
from domain.events.collaboration.errors import (
    CannotInviteOwner,
    CannotInviteSelf,
    InvalidCollaborator,
)
from domain.events.collaboration.value_objects import CollaboratorRole

# ── Constants ──────────────────────────────────────────────────────

MAX_ACTIVE_COLLABORATORS_PER_EVENT = 50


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
        self._validate_role_vendor_binding(self.role, self.vendor_profile_id)

    @classmethod
    def create(
        cls,
        *,
        id: uuid.UUID,
        event_id: uuid.UUID,
        user_id: uuid.UUID,
        role: CollaboratorRole,
        invited_by_id: uuid.UUID,
        owner_id: uuid.UUID,
        vendor_profile_id: uuid.UUID | None = None,
    ) -> "Collaborator":
        """Factory that enforces self-invite and owner-invite guards.

        ``owner_id`` is the event owner's user id. The guards are called
        unconditionally — callers cannot forget to invoke them.
        """
        cls.validate_cannot_invite_self(user_id, invited_by_id)
        cls.validate_cannot_invite_owner(user_id, owner_id)
        return cls(
            id=id,
            event_id=event_id,
            user_id=user_id,
            role=role,
            invited_by_id=invited_by_id,
            vendor_profile_id=vendor_profile_id,
        )

    def change_role(self, new_role: CollaboratorRole) -> None:
        """Change the collaborator's role."""
        self._validate_role(new_role)
        self._validate_role_vendor_binding(new_role, self.vendor_profile_id)
        self.role = new_role
        self.updated_at = utc_now()

    def remove(self) -> None:
        """Soft-delete this collaborator.

        The application layer should listen for the CollaboratorRemoved
        event (pulled via ``pull_events()``) and invalidate any live
        sessions or API tokens tied to this collaborator's access grant.
        """
        self.is_active = False
        self.removed_at = utc_now()
        self.updated_at = utc_now()

    def reactivate(self) -> None:
        """Reactivate a removed collaborator.

        Re-validates all role/vendor invariants — does not simply flip
        the flag, ensuring a stale or over-privileged role cannot be
        silently restored.
        """
        self._validate_role(self.role)
        self._validate_role_vendor_binding(self.role, self.vendor_profile_id)
        self.is_active = True
        self.removed_at = None
        self.updated_at = utc_now()

    # ── Static guards (also called from create()) ────────────────────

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

    # ── Private validators ───────────────────────────────────────────

    @staticmethod
    def _validate_role(role: CollaboratorRole) -> None:
        if not isinstance(role, CollaboratorRole):
            raise InvalidCollaborator(f"Invalid collaborator role: {role}")

    @staticmethod
    def _validate_role_vendor_binding(
        role: CollaboratorRole, vendor_profile_id: uuid.UUID | None
    ) -> None:
        """Ensure role ↔ vendor_profile_id consistency."""
        if role == CollaboratorRole.VENDOR_READ and vendor_profile_id is None:
            raise InvalidCollaborator(
                "vendor_read role requires a vendor_profile_id"
            )
        if role == CollaboratorRole.CO_PLANNER and vendor_profile_id is not None:
            raise InvalidCollaborator(
                "co_planner role must not have a vendor_profile_id"
            )
