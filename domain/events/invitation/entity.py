"""Guest invitation entity — tracks the lifecycle of RSVP invitations."""

import secrets
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from domain.events.shared.utils import utc_now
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

# ── Constants ──────────────────────────────────────────────────────

_TOKEN_LENGTH_BYTES = 48  # secrets.token_urlsafe(48) → 64 URL-safe chars
_MIN_TOKEN_LENGTH = 32  # reject tokens shorter than this at construction
_DEFAULT_TOKEN_EXPIRY = timedelta(days=30)
_REMINDER_COOLDOWN = timedelta(hours=24)

# Statuses that may legally receive an RSVP response.
_RsvpABLE_STATUSES: frozenset[InvitationStatus] = frozenset(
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

    # ── Business rules ──────────────────────────────────────────────

    def prepare_to_send(self) -> None:
        """Validate preconditions before sending an invitation."""
        if not self.guest_email:
            raise GuestHasNoEmail(f"Guest '{self.guest_name}' has no email address.")

    def mark_sent(self) -> None:
        """Record that the invitation email was dispatched."""
        now = utc_now()
        self.status = InvitationStatus.SENT
        self.sent_at = now
        self.token_expires_at = now + _DEFAULT_TOKEN_EXPIRY
        self.updated_at = now

    def mark_opened(self) -> None:
        """Record that the guest opened the invitation."""
        if self.status == InvitationStatus.NOT_SENT:
            return  # can't open what was never sent
        self.status = InvitationStatus.OPENED
        self.opened_at = utc_now()
        self.updated_at = utc_now()

    def mark_bounced(self) -> None:
        """Record that the email bounced."""
        self.status = InvitationStatus.BOUNCED
        self.updated_at = utc_now()

    def prepare_reminder(self) -> None:
        """Validate preconditions before sending a reminder."""
        if not self.guest_email:
            raise GuestHasNoEmail(f"Guest '{self.guest_name}' has no email address.")
        if self.status == InvitationStatus.NOT_SENT:
            raise InvitationAlreadySent("Send an invitation before sending reminders.")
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
        self.reminder_count += 1
        self.last_reminder_at = now
        self.status = InvitationStatus.REMINDER_SENT
        # Rotate the token so a stale leaked link is invalidated.
        self.rsvp_token = _generate_token()
        self.token_expires_at = now + _DEFAULT_TOKEN_EXPIRY
        self.updated_at = now

    def record_rsvp(self, response: RsvpResponse) -> None:
        """Record the guest's RSVP response.

        Only accepted when the invitation has actually been sent.
        """
        if self.status not in _RsvpABLE_STATUSES:
            raise InvitationNotSent(
                f"Cannot record RSVP on a '{self.status.value}' invitation. "
                "The invitation must be sent first."
            )
        self.rsvp_response = response
        self.updated_at = utc_now()

    def validate_token(self, token: str) -> None:
        """Validate that the token is non-empty, meets minimum length, and has not expired."""
        if not token:
            raise InvalidRsvpToken("RSVP token is required.")
        if len(token) < _MIN_TOKEN_LENGTH:
            raise InvalidRsvpToken("RSVP token is too short — possible forgery.")
        if utc_now() > self.token_expires_at:
            raise ExpiredRsvpToken("RSVP token has expired.")

    def refresh_token_from_guest(self, guest_email: str, guest_name: str) -> None:
        """Update the denormalized snapshot when the source guest record changes.

        This avoids needing to void and recreate the invitation for
        minor contact-info corrections.
        """
        self.guest_email = guest_email
        self.guest_name = guest_name
        self.updated_at = utc_now()

    # ── Validators ───────────────────────────────────────────────────

    @staticmethod
    def _validate_token_length(token: str) -> None:
        if len(token) < _MIN_TOKEN_LENGTH:
            raise InvalidRsvpToken(
                f"RSVP token must be at least {_MIN_TOKEN_LENGTH} characters"
            )
