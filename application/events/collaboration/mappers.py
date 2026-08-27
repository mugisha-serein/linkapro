"""Mappers for the collaboration application module.

Internal mappers: domain entity → internal DTO
Vendor mappers: Django model → vendor-safe DTO

Vendor mappers NEVER expose budget, planner identity, or internal metadata.
"""

from application.events.collaboration.dtos import (
    CollaboratorDTO,
    CollaboratorInvitationDTO,
    VendorEventDTO,
    VendorTimelineBlockDTO,
)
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
# These map Django models directly to vendor-safe DTOs.
# They NEVER expose budget, planner identity, or internal metadata.


def to_vendor_event_dto(event) -> VendorEventDTO:
    """Map a Django Event model to a vendor-safe DTO.

    Only vendor-safe fields are included:
      id, name, event_type, event_date, venue, expected_guests,
      status, country, currency.

    Deliberately excluded:
      total_budget, planner_id, planner_name, is_deleted,
      template_version, deleted_at, any internal metadata.
    """
    return VendorEventDTO(
        id=event.id,
        name=event.name,
        event_type=event.event_type,
        event_date=event.event_date,
        venue=event.venue,
        expected_guests=event.expected_guests,
        status=event.status,
        country=event.country,
        currency=event.currency,
    )


def to_vendor_timeline_block_dto(block) -> VendorTimelineBlockDTO:
    """Map a Django TimelineBlock model to a vendor-safe DTO.

    Only vendor-safe fields are included:
      id, title, start_time, end_time, description, location, order.

    Deliberately excluded:
      event_id (inferred from URL), created_at, updated_at.
    """
    return VendorTimelineBlockDTO(
        id=block.id,
        title=block.title,
        start_time=block.start_time,
        end_time=block.end_time,
        description=block.description or "",
        location=block.location or "",
        order=block.order,
    )
