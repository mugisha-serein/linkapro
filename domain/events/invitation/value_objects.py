"""Value objects for the guest invitation aggregate."""

from enum import Enum


class InvitationStatus(str, Enum):
    """Lifecycle status of a guest invitation."""

    NOT_SENT = "not_sent"
    SENT = "sent"
    OPENED = "opened"
    REMINDER_SENT = "reminder_sent"
    BOUNCED = "bounced"


class RsvpResponse(str, Enum):
    """The guest's RSVP response."""

    PENDING = "pending"
    ACCEPTED = "accepted"
    DECLINED = "declined"
    MAYBE = "maybe"
