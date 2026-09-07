"""Collaboration query handlers for the event planning application layer.

Naming convention:
  - Queries read state (read operations)
  - Handlers return DTOs, never domain entities to Interface
  - Query classes are frozen dataclasses that describe the query intent
"""

import uuid
from dataclasses import dataclass

from application.events.collaboration.dtos import (
    CollaboratorDTO,
    CollaboratorInvitationDTO,
    VendorEventDTO,
    VendorTimelineBlockDTO,
)
from application.events.collaboration.mappers import (
    to_collaborator_dto,
    to_invitation_dto,
    to_vendor_event_dto,
    to_vendor_timeline_block_dto,
)
from application.events.shared.ports import (
    VendorEventReadPort,
    VendorTimelineReadPort,
)
from domain.events.collaboration.interfaces import CollaboratorRepository
from domain.events.collaboration.invitation_interfaces import CollaboratorInvitationRepository


# ── Query classes ───────────────────────────────────────────────────
# These describe the query intent.  The handler methods accept
# the same parameters directly — the classes exist for documentation
# and type safety in the command/query boundary.


@dataclass(frozen=True)
class GetInvitationQuery:
    """Get a single collaboration invitation by ID."""
    invitation_id: uuid.UUID


@dataclass(frozen=True)
class ListMyPendingInvitationsQuery:
    """List all pending invitations for a specific user."""
    user_id: uuid.UUID


@dataclass(frozen=True)
class ListEventInvitationsQuery:
    """List all invitations for an event (any status)."""
    event_id: uuid.UUID
    include_expired: bool = False


@dataclass(frozen=True)
class ListEventCollaboratorsQuery:
    """List all collaborators for an event."""
    event_id: uuid.UUID
    include_inactive: bool = False


@dataclass(frozen=True)
class GetVendorVisibleEventQuery:
    """Get event details visible to a vendor collaborator."""
    event_id: uuid.UUID
    user_id: uuid.UUID


@dataclass(frozen=True)
class GetVendorVisibleTimelineQuery:
    """Get timeline blocks visible to a vendor collaborator."""
    event_id: uuid.UUID
    user_id: uuid.UUID


# ── Query handlers ──────────────────────────────────────────────────


class CollaborationQueryHandlers:
    def __init__(
        self,
        collaborator_repo: CollaboratorRepository,
        invitation_repo: CollaboratorInvitationRepository | None = None,
        vendor_event_reader: VendorEventReadPort | None = None,
        vendor_timeline_reader: VendorTimelineReadPort | None = None,
    ):
        self.collaborator_repo = collaborator_repo
        self.invitation_repo = invitation_repo
        self.vendor_event_reader = vendor_event_reader
        self.vendor_timeline_reader = vendor_timeline_reader

    def list_collaborators(
        self, event_id: uuid.UUID, include_inactive: bool = False
    ) -> list[CollaboratorDTO]:
        """ListEventCollaboratorsQuery handler."""
        collaborators = self.collaborator_repo.list_by_event(
            event_id, include_inactive=include_inactive
        )
        return [to_collaborator_dto(c) for c in collaborators]

    def get_collaborator(
        self, event_id: uuid.UUID, user_id: uuid.UUID
    ) -> CollaboratorDTO | None:
        collaborator = self.collaborator_repo.get_by_event_and_user(event_id, user_id)
        if not collaborator:
            return None
        return to_collaborator_dto(collaborator)

    def list_pending_invitations(
        self, event_id: uuid.UUID
    ) -> list[CollaboratorInvitationDTO]:
        """List pending invitations for an event."""
        if self.invitation_repo is None:
            return []
        invitations = self.invitation_repo.list_pending_by_event(event_id)
        return [to_invitation_dto(inv) for inv in invitations]

    def list_invitations(
        self, event_id: uuid.UUID, include_expired: bool = False
    ) -> list[CollaboratorInvitationDTO]:
        """ListEventInvitationsQuery handler."""
        if self.invitation_repo is None:
            return []
        invitations = self.invitation_repo.list_by_event(
            event_id, include_expired=include_expired
        )
        return [to_invitation_dto(inv) for inv in invitations]

    def get_invitation(
        self, invitation_id: uuid.UUID
    ) -> CollaboratorInvitationDTO | None:
        """GetInvitationQuery handler."""
        if self.invitation_repo is None:
            return None
        invitation = self.invitation_repo.get_by_id(invitation_id)
        if not invitation:
            return None
        return to_invitation_dto(invitation)

    # ── Vendor-safe queries ─────────────────────────────────────────
    # These return ONLY vendor-safe DTOs.  They NEVER expose budget,
    # planner identity, guest data, checklist data, or workspace data.
    #
    # Authorization uses the domain CollaboratorRepository — never
    # Infrastructure models.  Data retrieval uses injected read ports.

    def _is_active_vendor(self, event_id: uuid.UUID, user_id: uuid.UUID) -> bool:
        """Check if user is an active vendor collaborator on the event.

        Uses the domain CollaboratorRepository — not Infrastructure models.
        """
        collab = self.collaborator_repo.get_by_event_and_user(event_id, user_id)
        if collab is None:
            return False
        if not collab.is_active:
            return False
        from domain.events.collaboration.value_objects import CollaboratorRole
        return collab.role == CollaboratorRole.VENDOR

    def get_vendor_visible_event(
        self, event_id: uuid.UUID, user_id: uuid.UUID
    ) -> VendorEventDTO | None:
        """GetVendorVisibleEventQuery handler.

        Returns event basic details visible to a vendor collaborator.
        Authorization: user must be an active vendor collaborator.
        """
        # 1. Authorize — uses domain repository, not Infrastructure.
        if not self._is_active_vendor(event_id, user_id):
            return None

        # 2. Read — through injected port.
        if self.vendor_event_reader is None:
            return None
        event_data = self.vendor_event_reader.get_vendor_visible_event(event_id)
        if event_data is None:
            return None

        # 3. Map to vendor-safe DTO.
        return to_vendor_event_dto(event_data)

    def get_vendor_visible_timeline(
        self, event_id: uuid.UUID, user_id: uuid.UUID
    ) -> list[VendorTimelineBlockDTO]:
        """GetVendorVisibleTimelineQuery handler.

        Returns vendor-visible timeline blocks for an event.
        Authorization: user must be an active vendor collaborator.
        """
        # 1. Authorize — uses domain repository, not Infrastructure.
        if not self._is_active_vendor(event_id, user_id):
            return []

        # 2. Read — through injected port.
        if self.vendor_timeline_reader is None:
            return []
        timeline_data = self.vendor_timeline_reader.get_vendor_visible_timeline(
            event_id
        )

        # 3. Map to vendor-safe DTOs.
        return [to_vendor_timeline_block_dto(block) for block in timeline_data]
