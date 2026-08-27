"""Invitation query handlers for the event planning application layer."""

import uuid

from application.events.invitation.dtos import (
    InvitationDTO,
    InvitationStatusDTO,
    RsvpSummaryDTO,
)
from application.events.invitation.mappers import to_invitation_dto
from application.events.shared.authorization import (
    AuthorizationError,
    require_owner_or_co_planner,
)
from domain.events.collaboration.interfaces import CollaboratorRepository
from domain.events.event.errors import EventNotFound
from domain.events.event.interfaces import IEventRepository
from domain.events.guests.interfaces import IGuestEntryRepository
from domain.events.invitation.interfaces import InvitationRepository


class InvitationQueryHandlers:
    def __init__(
        self,
        invitation_repo: InvitationRepository,
        event_repo: IEventRepository | None = None,
        collaborator_repo: CollaboratorRepository | None = None,
        guest_repo: IGuestEntryRepository | None = None,
    ):
        self.invitation_repo = invitation_repo
        self.event_repo = event_repo
        self.collaborator_repo = collaborator_repo
        self.guest_repo = guest_repo

    def get_invitation_by_guest(
        self,
        guest_id: uuid.UUID,
        actor_id: uuid.UUID | None = None,
    ) -> InvitationDTO | None:
        invitation = self.invitation_repo.get_by_guest(guest_id)
        if not invitation:
            return None
        if actor_id is not None and self.event_repo is not None:
            self._require_read_access(invitation.event_id, actor_id)
        return to_invitation_dto(invitation)

    def list_invitations_by_event(
        self,
        event_id: uuid.UUID,
        actor_id: uuid.UUID | None = None,
    ) -> list[InvitationDTO]:
        if actor_id is not None and self.event_repo is not None:
            self._require_read_access(event_id, actor_id)
        invitations = self.invitation_repo.list_by_event(event_id)
        return [to_invitation_dto(inv) for inv in invitations]

    def get_rsvp_summary(
        self, event_id: uuid.UUID, actor_id: uuid.UUID | None = None
    ) -> RsvpSummaryDTO:
        """Compute aggregate RSVP statistics for an event."""
        if actor_id is not None and self.event_repo is not None:
            self._require_read_access(event_id, actor_id)

        guests = self.guest_repo.list_by_event(event_id) if self.guest_repo else []
        invitations = self.invitation_repo.list_by_event(event_id)

        total = len(guests)
        accepted = sum(1 for g in guests if g.rsvp_status.value == "accepted")
        declined = sum(1 for g in guests if g.rsvp_status.value == "declined")
        maybe = sum(1 for g in guests if g.rsvp_status.value == "maybe")
        responded = accepted + declined + maybe
        pending = total - responded
        response_rate = round((responded / total * 100), 1) if total else 0.0
        invited = sum(1 for i in invitations if i.status.value != "not_sent")
        reminders = sum(i.reminder_count for i in invitations)

        return RsvpSummaryDTO(
            total_guests=total,
            accepted=accepted,
            declined=declined,
            maybe=maybe,
            pending=pending,
            response_rate=response_rate,
            invitations_sent=invited,
            reminders_sent=reminders,
        )

    def get_invitation_status(
        self,
        event_id: uuid.UUID,
        guest_id: uuid.UUID,
        actor_id: uuid.UUID | None = None,
    ) -> InvitationStatusDTO | None:
        """Return lightweight invitation status for a single guest."""
        if actor_id is not None and self.event_repo is not None:
            self._require_read_access(event_id, actor_id)

        invitation = self.invitation_repo.get_by_guest(guest_id)
        if not invitation:
            return None
        return InvitationStatusDTO(
            id=invitation.id,
            status=invitation.status.value,
            sent_at=invitation.sent_at,
            last_reminder_at=invitation.last_reminder_at,
            reminder_count=invitation.reminder_count,
            max_reminders=invitation.max_reminders,
            opened_at=invitation.opened_at,
        )

    def _require_read_access(self, event_id: uuid.UUID, actor_id: uuid.UUID) -> None:
        event = self.event_repo.get_by_id(event_id)
        if not event:
            raise EventNotFound("Event not found")
        if event.planner_id == actor_id:
            return
        if self.collaborator_repo is not None:
            collab = self.collaborator_repo.get_by_event_and_user(event_id, actor_id)
            if collab and collab.is_active:
                return
        raise AuthorizationError(
            "You do not have permission to view this event's invitations."
        )
