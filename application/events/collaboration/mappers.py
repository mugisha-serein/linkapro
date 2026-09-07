"""Mappers for the collaboration application module.

Internal mappers: domain entity → internal DTO
Vendor mappers: read-model data → vendor-safe DTO

Vendor mappers NEVER expose budget, planner identity, or internal metadata.
"""

from application.events.collaboration.dtos import (
    CollaboratorDTO,
    CollaboratorInvitationDTO,
    VendorEventDTO,
    VendorTimelineBlockDTO,
)
from application.events.shared.ports import VendorEventData, VendorTimelineBlockData
from domain.events.collaboration.entity import Collaborator
from domain.events.collaboration.invitation import CollaboratorInvitation


def to_collaborator_dto(c: Collaborator) -> CollaboratorDTO:
    return CollaboratorDTO(
        id=c.id,
        event_id=c.event_id,
        user_id=c.user_id,
        role=c.role.value,
        invited_by_id=c.invited_by_id,
        vendor_profile_id=c.vendor_profile_id,
        is_active=c.is_active,
        created_at=c.created_at,
        updated_at=c.updated_at,
    )


def to_invitation_dto(inv: CollaboratorInvitation) -> CollaboratorInvitationDTO:
    """Map domain entity to DTO.

    IMPORTANT: Token is NEVER included in the DTO.  It is a security
    credential that must not be exposed in API responses.
    """
    return CollaboratorInvitationDTO(
        id=inv.id,
        event_id=inv.event_id,
        inviter_id=inv.inviter_id,
        invitee_id=inv.invitee_id,
        role=inv.role.value,
        vendor_profile_id=inv.vendor_profile_id,
        status=inv.status.value,
        expires_at=inv.expires_at,
        accepted_at=inv.accepted_at,
        declined_at=inv.declined_at,
        revoked_at=inv.revoked_at,
        created_at=inv.created_at,
        updated_at=inv.updated_at,
    )


# ── Vendor-safe mappers ────────────────────────────────────────────
# These map read-model data to vendor-safe DTOs.
# They NEVER expose budget, planner identity, or internal metadata.


def to_vendor_event_dto(data: VendorEventData) -> VendorEventDTO:
    """Map vendor event read data to a vendor-safe DTO.

    Only vendor-safe fields are included:
      id, name, event_type, event_date, venue, expected_guests,
      status, country, currency.

    Deliberately excluded:
      total_budget, planner_id, planner_name, is_deleted,
      template_version, deleted_at, any internal metadata.
    """
    return VendorEventDTO(
        id=data.id,
        name=data.name,
        event_type=data.event_type,
        event_date=data.event_date,
        venue=data.venue,
        expected_guests=data.expected_guests,
        status=data.status,
        country=data.country,
        currency=data.currency,
    )


def to_vendor_timeline_block_dto(data: VendorTimelineBlockData) -> VendorTimelineBlockDTO:
    """Map vendor timeline read data to a vendor-safe DTO.

    Only vendor-safe fields are included:
      id, title, start_time, end_time, description, location, order.

    Deliberately excluded:
      event_id (inferred from URL), created_at, updated_at.
    """
    return VendorTimelineBlockDTO(
        id=data.id,
        title=data.title,
        start_time=data.start_time,
        end_time=data.end_time,
        description=data.description,
        location=data.location,
        order=data.order,
    )
