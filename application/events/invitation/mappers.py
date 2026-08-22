"""Mappers for the invitation application module."""

from application.events.invitation.dtos import InvitationDTO
from domain.events.invitation.entity import GuestInvitation


def to_invitation_dto(inv: GuestInvitation) -> InvitationDTO:
    return InvitationDTO(
        id=inv.id,
        guest_id=inv.guest_id,
        event_id=inv.event_id,
        status=inv.status.value,
        rsvp_token=inv.rsvp_token,
        rsvp_response=inv.rsvp_response.value,
        sent_at=inv.sent_at,
        opened_at=inv.opened_at,
        reminder_count=inv.reminder_count,
        max_reminders=inv.max_reminders,
        last_reminder_at=inv.last_reminder_at,
        token_expires_at=inv.token_expires_at,
        created_at=inv.created_at,
        updated_at=inv.updated_at,
    )
