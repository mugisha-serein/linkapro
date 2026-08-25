"""Guest invitation entity — tracks the lifecycle of RSVP invitations."""

import secrets
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from domain.events.invitation.errors import (
    ExpiredRsvpToken,
    GuestHasNoEmail,
    InvalidRsvpToken,
    InvitationAlreadySent,
    InvitationNotSent,
    MaxRemindersReached,
    ReminderCooldownNotMet,
)
from domain.events.invitation.value_objects import InvitationStatus, RsvpResponse
from domain.events.shared.utils import utc_now

# ── Constants ──────────────────────────────────────────────────────

_TOKEN_LENGTH_BYTES = 48  # secrets.token_urlsafe(48) → 64 URL-safe chars
_MIN_TOKEN_LENGTH = 32  # reject tokens shorter than this at construction
_DEFAULT_TOKEN_EXPIRY = timedelta(days=30)
_REMINDER_COOLDOWN = timedelta(hours=24)

# Fields that are part of the denormalized snapshot and must not be
# mutated directly after construction.
_SNAPSHOT_FIELDS: frozenset[str] = frozenset(
    {
        "guest_email",
        "guest_name",
        "event_name",
        "event_date",
        "event_venue",
        "planner_name",
    }
)

# Statuses that may legally receive an RSVP response.
_RsvpABLE_STATUSES: frozenset[InvitationStatus] = frozenset(
    {InvitationStatus.SENT, InvitationStatus.OPENED, InvitationStatus.REMINDER_SENT}
)

# Statuses from which marking as sent is allowed.
_SENDABLE_STATUSES: frozenset[InvitationStatus] = frozenset(
    {InvitationStatus.NOT_SENT}
)

# Statuses from which opening is allowed (must have been sent at least once).
_OPENABLE_STATUSES: frozenset[InvitationStatus] = frozenset(
    {InvitationStatus.SENT, InvitationStatus.REMINDER_SENT, InvitationStatus.OPENED}
)

# Statuses from which bouncing is allowed.
_BOUNCEABLE_STATUSES: frozenset[InvitationStatus] = frozenset(
    {InvitationStatus.SENT, InvitationStatus.OPENED, InvitationStatus.REMINDER_SENT}
)


def _generate_token() -> str:
    """Generate a URL-safe RSVP token meeting minimum entropy."""
    return secrets.token_urlsafe(_TOKEN_LENGTH_BYTES)


@dataclass
class GuestInvitation:
    """Tracks invitation state for a single guest."""

    id: uuid.UUID
    guest_id: uuid.UUID
    event_id: uuid.UUID
    guest_email: str
    guest_name: str
    event_name: str
    event_date: datetime
    event_venue: str
    planner_name: str

    status: InvitationStatus = InvitationStatus.NOT_SENT
    rsvp_token: str = field(default_factory=_generate_token)
    rsvp_response: RsvpResponse = RsvpResponse.PENDING

    sent_at: datetime | None = None
    opened_at: datetime | None = None
    reminder_count: int = 0
    max_reminders: int = 3
    last_reminder_at: datetime | None = None

    token_expires_at: datetime = field(
        default_factory=lambda: utc_now() + _DEFAULT_TOKEN_EXPIRY
    )

    created_at: datetime = field(default_factory=utc_now)
    updated_at: datetime = field(default_factory=utc_now)

    def __post_init__(self) -> None:
        self._validate_token_length(self.rsvp_token)
        # Mark construction as complete — __setattr__ guards activate now.
        object.__setattr__(self, "_constructed", True)

    def __setattr__(self, name: str, value: object) -> None:
        """Prevent direct mutation of denormalized snapshot fields.

        During construction, all assignments are allowed.  After
        construction, snapshot fields can only be changed through
        ``refresh_token_from_guest()``.
        """
        if (
            getattr(self, "_constructed", False)
            and name in _SNAPSHOT_FIELDS
        ):
            raise InvitationAlreadySent(
                f"Cannot directly set '{name}'. "
                "Use refresh_token_from_guest() to update snapshot fields."
            )
        super().__setattr__(name, value)

    # ── Business rules ──────────────────────────────────────────────

    def prepare_to_send(self) -> None:
        """Validate preconditions before sending an invitation."""
        if not self.guest_email:
            raise GuestHasNoEmail(f"Guest '{self.guest_name}' has no email address.")

    def mark_sent(self) -> None:
        """Record that the invitation email was dispatched.

        Only allowed from NOT_SENT status to prevent duplicate sends.
        """
        if self.status not in _SENDABLE_STATUSES:
            raise InvitationAlreadySent(
                f"Cannot mark invitation as sent from '{self.status.value}' status. "
                "Use mark_reminder_sent for resending."
            )
        now = utc_now()
        object.__setattr__(self, "status", InvitationStatus.SENT)
        object.__setattr__(self, "sent_at", now)
        object.__setattr__(self, "token_expires_at", now + _DEFAULT_TOKEN_EXPIRY)
        object.__setattr__(self, "updated_at", now)

    def mark_opened(self) -> None:
        """Record that the guest opened the invitation.

        Only allowed for invitations that have been sent at least once.
        """
        if self.status not in _OPENABLE_STATUSES:
            return  # silently ignore for NOT_SENT (can't open what wasn't sent)
        now = utc_now()
        object.__setattr__(self, "status", InvitationStatus.OPENED)
        object.__setattr__(self, "opened_at", now)
        object.__setattr__(self, "updated_at", now)

    def mark_bounced(self) -> None:
        """Record that the email bounced.

        Only allowed for invitations that have been sent.
        """
        if self.status not in _BOUNCEABLE_STATUSES:
            raise InvitationNotSent(
                f"Cannot record bounce for a '{self.status.value}' invitation. "
                "The invitation must be sent first."
            )
        object.__setattr__(self, "status", InvitationStatus.BOUNCED)
        object.__setattr__(self, "updated_at", utc_now())

    def prepare_reminder(self) -> None:
        """Validate preconditions before sending a reminder."""
        if not self.guest_email:
            raise GuestHasNoEmail(f"Guest '{self.guest_name}' has no email address.")
        if self.status == InvitationStatus.NOT_SENT:
            raise InvitationAlreadySent("Send an invitation before sending reminders.")
        if self.status == InvitationStatus.BOUNCED:
            raise InvitationAlreadySent(
                "Cannot send a reminder for a bounced invitation."
            )
        if self.reminder_count >= self.max_reminders:
            raise MaxRemindersReached(
                f"Maximum reminders ({self.max_reminders}) already sent."
            )
        if self.last_reminder_at is not None:
            elapsed = utc_now() - self.last_reminder_at
            if elapsed < _REMINDER_COOLDOWN:
                raise ReminderCooldownNotMet(
                    f"Must wait {_REMINDER_COOLDOWN} between reminders. "
                    f"Try again in {_REMINDER_COOLDOWN - elapsed}."
                )

    def mark_reminder_sent(self) -> None:
        """Record that a reminder was dispatched and rotate the token.

        Rotating ensures a previously-leaked link becomes invalid once
        the new reminder (containing the fresh token) is sent.
        """
        now = utc_now()
        object.__setattr__(self, "reminder_count", self.reminder_count + 1)
        object.__setattr__(self, "last_reminder_at", now)
        object.__setattr__(self, "status", InvitationStatus.REMINDER_SENT)
        # Rotate the token so a stale leaked link is invalidated.
        object.__setattr__(self, "rsvp_token", _generate_token())
        object.__setattr__(self, "token_expires_at", now + _DEFAULT_TOKEN_EXPIRY)
        object.__setattr__(self, "updated_at", now)

    def record_rsvp(self, response: RsvpResponse) -> None:
        """Record the guest's RSVP response.

        Only accepted when the invitation has actually been sent.
        """
        if not isinstance(response, RsvpResponse):
            raise InvalidRsvpToken(
                f"RSVP response must be a valid RsvpResponse enum value, "
                f"got {type(response).__name__}"
            )
        if self.status not in _RsvpABLE_STATUSES:
            raise InvitationNotSent(
                f"Cannot record RSVP on a '{self.status.value}' invitation. "
                "The invitation must be sent first."
            )
        object.__setattr__(self, "rsvp_response", response)
        object.__setattr__(self, "updated_at", utc_now())

    def validate_token(self, token: str) -> None:
        """Validate that the provided token matches and has not expired."""
        if not token:
            raise InvalidRsvpToken("RSVP token is required.")
        if len(token) < _MIN_TOKEN_LENGTH:
            raise InvalidRsvpToken("RSVP token is too short — possible forgery.")
        if secrets.compare_digest(token, self.rsvp_token) is False:
            raise InvalidRsvpToken("RSVP token does not match.")
        if utc_now() > self.token_expires_at:
            raise ExpiredRsvpToken("RSVP token has expired.")

    def refresh_token_from_guest(self, guest_email: str, guest_name: str) -> None:
        """Update the denormalized snapshot when the source guest record changes.

        This is the **only** sanctioned way to change snapshot fields
        (guest_email, guest_name).  All other mutations are blocked
        by ``__setattr__``.
        """
        object.__setattr__(self, "guest_email", guest_email)
        object.__setattr__(self, "guest_name", guest_name)
        object.__setattr__(self, "updated_at", utc_now())

    # ── Validators ───────────────────────────────────────────────────

    @staticmethod
    def _validate_token_length(token: str) -> None:
        if len(token) < _MIN_TOKEN_LENGTH:
            raise InvalidRsvpToken(
                f"RSVP token must be at least {_MIN_TOKEN_LENGTH} characters"
            )
