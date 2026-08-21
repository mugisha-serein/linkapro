"""Guest invitation aggregate.

Provides domain entities, value objects, errors, domain events, and repository
interfaces for managing RSVP invitations and reminders.
"""

from domain.events.invitation.entity import GuestInvitation
from domain.events.invitation.errors import (
    GuestHasNoEmail,
    InvalidRsvpToken,
    InvitationAlreadySent,
    InvitationError,
    MaxRemindersReached,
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
    "GuestHasNoEmail",
    "GuestInvitation",
    "InvalidRsvpToken",
    "InvitationAlreadySent",
    "InvitationBounced",
    "InvitationError",
    "InvitationRepository",
    "InvitationSent",
    "InvitationStatus",
    "MaxRemindersReached",
    "ReminderCooldownNotMet",
    "ReminderSent",
    "RsvpReceived",
    "RsvpResponse",
]
