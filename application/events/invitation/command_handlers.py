"""Invitation command handlers for the event planning application layer.

Handles the RSVP invitation lifecycle: send, remind, record response.
Token generation uses secrets.token_urlsafe (cryptographically secure).
"""

import uuid
from datetime import UTC, datetime

from application.events.invitation.commands import (
    RecordRsvpCommand,
    SendBulkInvitationsCommand,
    SendBulkRemindersCommand,
    SendInvitationCommand,
    SendReminderCommand,
)
from application.events.invitation.dtos import InvitationDTO, RsvpResultDTO
from application.events.invitation.mappers import to_invitation_dto
from application.events.shared.authorization import require_owner_or_co_planner
from domain.events.event.interfaces import IEventRepository
from domain.shared.utils import utc_now
from domain.events.guests.interfaces import IGuestEntryRepository
from domain.events.invitation.entity import GuestInvitation
from domain.events.invitation.errors import (
    MaxRemindersReached,
    ReminderCooldownNotMet,
)
from domain.events.invitation.events import (
    InvitationSent,
    ReminderSent,
    RsvpReceived,
)
from domain.events.invitation.interfaces import InvitationRepository
from domain.events.invitation.value_objects import RsvpResponse


class InvitationCommandHandlers:
    def __init__(
        self,
        invitation_repo: InvitationRepository,
        event_repo: IEventRepository,
        guest_repo: IGuestEntryRepository,
        event_dispatcher,
    ):
        self.invitation_repo = invitation_repo
        self.event_repo = event_repo
        self.guest_repo = guest_repo
        self.event_dispatcher = event_dispatcher

    def send_invitation(self, cmd: SendInvitationCommand) -> InvitationDTO:
        """Send an RSVP invitation to a single guest.

        Enforces:
        - Actor must be owner or co_planner
        - Guest must have an email
        """
        event = self.event_repo.get_by_id(cmd.event_id)
        if not event:
            raise ValueError("Event not found")

        require_owner_or_co_planner(
            event_planner_id=event.planner_id,
            actor_id=cmd.actor_id,
        )

        guest = self.guest_repo.get_by_id(cmd.guest_id)
        if not guest or guest.event_id != cmd.event_id:
            raise ValueError("Guest not found")

        # Get or create invitation
        invitation = self.invitation_repo.get_by_guest(cmd.guest_id)
        if not invitation:
            invitation = GuestInvitation(
                id=uuid.uuid4(),
                guest_id=cmd.guest_id,
                event_id=cmd.event_id,
                guest_email=guest.email or "",
                guest_name=guest.full_name,
                event_name=event.name,
                event_date=datetime.combine(
                    event.event_date, datetime.min.time(), tzinfo=UTC
                ),
                event_venue=event.venue or "TBD",
                planner_name=str(event.planner_id),
            )

        invitation.prepare_to_send()
        invitation.mark_sent()
        saved = self.invitation_repo.save(invitation)

        self.event_dispatcher.dispatch(
            InvitationSent(
                guest_id=saved.guest_id,
                event_id=saved.event_id,
                guest_email=saved.guest_email,
                occurred_at=utc_now(),
            )
        )
        return to_invitation_dto(saved)

    def send_bulk_invitations(self, cmd: SendBulkInvitationsCommand) -> dict[str, int]:
        """Send invitations to all guests who haven't been invited yet.

        Returns a summary dict with sent/skipped/failed counts.
        """
        event = self.event_repo.get_by_id(cmd.event_id)
        if not event:
            raise ValueError("Event not found")

        require_owner_or_co_planner(
            event_planner_id=event.planner_id,
            actor_id=cmd.actor_id,
        )

        guests = self.guest_repo.list_by_event(cmd.event_id)
        results = {"sent": 0, "skipped": 0, "failed": 0}

        for guest in guests:
            if not guest.email:
                results["skipped"] += 1
                continue

            try:
                invitation = self.invitation_repo.get_by_guest(guest.id)
                if not invitation:
                    invitation = GuestInvitation(
                        id=uuid.uuid4(),
                        guest_id=guest.id,
                        event_id=cmd.event_id,
                        guest_email=guest.email,
                        guest_name=guest.full_name,
                        event_name=event.name,
                        event_date=datetime.combine(
                            event.event_date, datetime.min.time(), tzinfo=UTC
                        ),
                        event_venue=event.venue or "TBD",
                        planner_name=str(event.planner_id),
                    )

                if invitation.status.value not in ("not_sent", "bounced"):
                    results["skipped"] += 1
                    continue

                invitation.prepare_to_send()
                invitation.mark_sent()
                self.invitation_repo.save(invitation)

                self.event_dispatcher.dispatch(
                    InvitationSent(
                        guest_id=guest.id,
                        event_id=cmd.event_id,
                        guest_email=guest.email,
                        occurred_at=utc_now(),
                    )
                )
                results["sent"] += 1
            except Exception:  # noqa: BLE001
                results["failed"] += 1

        return results

    def send_reminder(self, cmd: SendReminderCommand) -> InvitationDTO:
        """Send a reminder to a single guest.

        Enforces:
        - 24h cooldown between reminders
        - Max reminders cap
        """
        event = self.event_repo.get_by_id(cmd.event_id)
        if not event:
            raise ValueError("Event not found")

        require_owner_or_co_planner(
            event_planner_id=event.planner_id,
            actor_id=cmd.actor_id,
        )

        guest = self.guest_repo.get_by_id(cmd.guest_id)
        if not guest or guest.event_id != cmd.event_id:
            raise ValueError("Guest not found")

        invitation = self.invitation_repo.get_by_guest(cmd.guest_id)
        if not invitation:
            raise ValueError("No invitation found for this guest")

        invitation.prepare_reminder()
        invitation.mark_reminder_sent()
        saved = self.invitation_repo.save(invitation)

        self.event_dispatcher.dispatch(
            ReminderSent(
                guest_id=saved.guest_id,
                event_id=saved.event_id,
                reminder_number=saved.reminder_count,
                occurred_at=utc_now(),
            )
        )
        return to_invitation_dto(saved)

    def send_bulk_reminders(self, cmd: SendBulkRemindersCommand) -> dict[str, int]:
        """Send reminders to all eligible guests."""
        event = self.event_repo.get_by_id(cmd.event_id)
        if not event:
            raise ValueError("Event not found")

        require_owner_or_co_planner(
            event_planner_id=event.planner_id,
            actor_id=cmd.actor_id,
        )

        guests = self.guest_repo.list_by_event(cmd.event_id)
        results = {"sent": 0, "skipped": 0, "failed": 0}

        for guest in guests:
            if not guest.email:
                results["skipped"] += 1
                continue

            invitation = self.invitation_repo.get_by_guest(guest.id)
            if not invitation:
                results["skipped"] += 1
                continue

            try:
                invitation.prepare_reminder()
                invitation.mark_reminder_sent()
                self.invitation_repo.save(invitation)
                results["sent"] += 1
            except (MaxRemindersReached, ReminderCooldownNotMet):
                results["skipped"] += 1
            except Exception:  # noqa: BLE001
                results["failed"] += 1

        return results

    def record_rsvp(self, cmd: RecordRsvpCommand) -> RsvpResultDTO:
        """Record a guest's RSVP response via the public link.

        This handler is called from the unauthenticated RSVP endpoint.
        Token validation is the authorization gate here (not actor_id).
        """
        invitation = self.invitation_repo.get_by_guest(cmd.guest_id)
        if not invitation:
            raise ValueError("Invitation not found")

        # Validate the token (expiry, length, match)
        invitation.validate_token(cmd.rsvp_token)

        response = RsvpResponse(cmd.response)
        invitation.record_rsvp(response)
        saved = self.invitation_repo.save(invitation)

        self.event_dispatcher.dispatch(
            RsvpReceived(
                guest_id=saved.guest_id,
                event_id=saved.event_id,
                response=saved.rsvp_response.value,
                occurred_at=utc_now(),
            )
        )
        return RsvpResultDTO(
            invitation_id=saved.id,
            response=saved.rsvp_response.value,
            status=saved.status.value,
        )
