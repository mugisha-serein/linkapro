"""Guest invitation aggregate.

Provides domain entities, value objects, errors, domain events, and repository
interfaces for managing RSVP invitations and reminders.
"""

from domain.events.invitation.entity import GuestInvitation
from domain.events.invitation.errors import (
    ExpiredRsvpToken,
    GuestHasNoEmail,
    InvalidRsvpToken,
    InvitationAlreadySent,
    InvitationError,
    InvitationNotSent,
    MaxRemindersReached,
    ReminderCooldownNotMet,
)
from domain.events.invitation.events import (
    InvitationBounced,
    InvitationSent,
    ReminderSent,
    RsvpReceived,
)
from domain.events.invitation.interfaces import InvitationRepository
from domain.events.invitation.value_objects import InvitationStatus, RsvpResponse

__all__ = [
    "ExpiredRsvpToken",
    "GuestHasNoEmail",
    "GuestInvitation",
    "InvalidRsvpToken",
    "InvitationAlreadySent",
    "InvitationBounced",
    "InvitationError",
    "InvitationNotSent",
    "InvitationRepository",
    "InvitationSent",
    "InvitationStatus",
    "MaxRemindersReached",
    "ReminderCooldownNotMet",
    "ReminderSent",
    "RsvpReceived",
    "RsvpResponse",
]
