"""Notification adapter — loads raw invitation data for email context building.

This module exists because notification tasks need Django ORM model data
(email fields, user names, event names) that the domain entity doesn't carry.
It centralizes the interface→infrastructure dependency for notification purposes.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class InvitationNotificationContext:
    """Raw notification context loaded from the database for email sending."""

    invitee_email: str
    invitee_name: str
    inviter_name: str
    event_name: str
    event_date: str
    role_display: str


def load_invitation_notification_context(
    invitation_id: str | Any,
) -> InvitationNotificationContext | None:
    """Load notification context for a collaboration invitation.

    Returns None if the invitation is not found or has no email.
    This is the ONLY place in infrastructure that loads raw invitation
    model data for notification purposes.
    """
    from infrastructure.events.models import (
        CollaboratorInvitation as DjangoInvitation,
    )

    try:
        invitation = DjangoInvitation.objects.select_related(
            "event", "inviter", "invitee"
        ).get(id=invitation_id)
    except DjangoInvitation.DoesNotExist:
        logger.warning(
            "invitation_notification_invitation_not_found",
            extra={"invitation_id": str(invitation_id)},
        )
        return None

    invitee_email = invitation.invitee.email
    if not invitee_email:
        logger.warning(
            "invitation_notification_no_invitee_email",
            extra={"invitation_id": str(invitation_id)},
        )
        return None

    def _display_name(user):
        parts = [user.first_name, user.last_name]
        name = " ".join(p for p in parts if p).strip()
        return name or user.email

    role_display = (
        invitation.get_role_display()
        if hasattr(invitation, "get_role_display")
        else invitation.role
    )

    return InvitationNotificationContext(
        invitee_email=invitee_email,
        invitee_name=_display_name(invitation.invitee),
        inviter_name=_display_name(invitation.inviter),
        event_name=invitation.event.name,
        event_date=str(invitation.event.event_date),
        role_display=role_display,
    )
