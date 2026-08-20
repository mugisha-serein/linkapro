"""Guest invitation entity — tracks the lifecycle of RSVP invitations."""

import secrets
import uuid
from dataclasses import dataclass, field
from datetime import datetime

from domain.events._shared.utils import utc_now
from domain.events.invitation.errors import (
    GuestHasNoEmail,
    InvitationAlreadySent,
    InvalidRsvpToken,
    MaxRemindersReached,
)
from domain.events.invitation.value_objects import InvitationStatus, RsvpResponse


def _generate_token() -> str:
    """Generate a URL-safe RSVP token."""
    return secrets.token_urlsafe(48)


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

    created_at: datetime = field(default_factory=utc_now)
    updated_at: datetime = field(default_factory=utc_now)

    # ── Business rules ──────────────────────────────────────────────

    def prepare_to_send(self) -> None:
        """Validate preconditions before sending an invitation."""
        if not self.guest_email:
            raise GuestHasNoEmail(
                f"Guest '{self.guest_name}' has no email address."
            )

    def mark_sent(self) -> None:
        """Record that the invitation email was dispatched."""
        now = utc_now()
        self.status = InvitationStatus.SENT
        self.sent_at = now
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
            raise GuestHasNoEmail(
                f"Guest '{self.guest_name}' has no email address."
            )
        if self.status == InvitationStatus.NOT_SENT:
            raise InvitationAlreadySent(
                "Send an invitation before sending reminders."
            )
        if self.reminder_count >= self.max_reminders:
            raise MaxRemindersReached(
                f"Maximum reminders ({self.max_reminders}) already sent."
            )

    def mark_reminder_sent(self) -> None:
        """Record that a reminder was dispatched."""
        now = utc_now()
        self.reminder_count += 1
        self.last_reminder_at = now
        self.status = InvitationStatus.REMINDER_SENT
        self.updated_at = now

    def record_rsvp(self, response: RsvpResponse) -> None:
        """Record the guest's RSVP response."""
        self.rsvp_response = response
        self.updated_at = utc_now()

    @staticmethod
    def validate_token(token: str) -> None:
        """Raise if the token is empty."""
        if not token:
            raise InvalidRsvpToken("RSVP token is required.")
