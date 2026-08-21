"""Errors for the guest invitation aggregate."""


class InvitationError(Exception):
    """Base error for invitation operations."""


class GuestHasNoEmail(InvitationError):
    """Raised when attempting to invite a guest without an email address."""


class MaxRemindersReached(InvitationError):
    """Raised when the maximum number of reminders has been sent."""


class InvitationAlreadySent(InvitationError):
    """Raised when trying to send a duplicate invitation (use resend instead)."""


class InvalidRsvpToken(InvitationError):
    """Raised when an RSVP token is invalid or expired."""
