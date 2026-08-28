"""Guest command handlers for the event planning application layer."""

import uuid

from application.events.guests.commands import (
    AddGuestCommand,
    DeleteGuestCommand,
    UpdateGuestCommand,
)
from application.events.guests.dtos import GuestEntryDTO
from application.events.guests.mappers import to_guest_dto
from application.events.shared.authorization import (
    AuthorizationError,
    require_owner_for_event,
    require_write_access_for_event,
)
from domain.events.collaboration.interfaces import CollaboratorRepository
from domain.events.event.errors import EventNotFound
from domain.events.event.interfaces import IEventRepository
from domain.events.guests.entity import GuestEntry
from domain.events.guests.errors import GuestNotFound
from domain.events.guests.events import GuestAdded
from domain.events.guests.interfaces import IGuestEntryRepository
from domain.events.guests.value_objects import DietaryRestriction, RSVPStatus
from domain.shared.utils import utc_now


class GuestCommandHandlers:
    def __init__(
        self,
        guest_repo: IGuestEntryRepository,
        event_dispatcher,
        event_repo: IEventRepository | None = None,
        collaborator_repo: CollaboratorRepository | None = None,
    ):
        self.guest_repo = guest_repo
        self.event_dispatcher = event_dispatcher
        self.event_repo = event_repo
        self.collaborator_repo = collaborator_repo

    def add_guest(self, cmd: AddGuestCommand) -> GuestEntryDTO:
        require_write_access_for_event(
            event_repo=self.event_repo,
            event_id=cmd.event_id,
            actor_id=cmd.actor_id,
            collaborator_repo=self.collaborator_repo,
        )

        restrictions = [DietaryRestriction(r) for r in cmd.dietary_restrictions]
        guest = GuestEntry(
            id=uuid.uuid4(),
            event_id=cmd.event_id,
            full_name=cmd.full_name,
            email=cmd.email,
            phone=cmd.phone,
            dietary_restrictions=restrictions,
            plus_one=cmd.plus_one,
            notes=cmd.notes,
        )
        saved = self.guest_repo.save(guest)
        self.event_dispatcher.dispatch(
            GuestAdded(
                guest_id=saved.id, event_id=saved.event_id, occurred_at=utc_now()
            )
        )
        return to_guest_dto(saved)

    def update_guest(self, cmd: UpdateGuestCommand) -> GuestEntryDTO:
        guest = self.guest_repo.get_by_id(cmd.guest_id)
        if not guest:
            raise GuestNotFound("Guest not found")
        if guest.event_id != cmd.event_id:
            raise AuthorizationError("Guest does not belong to this event.")
        require_write_access_for_event(
            event_repo=self.event_repo,
            event_id=cmd.event_id,
            actor_id=cmd.actor_id,
            collaborator_repo=self.collaborator_repo,
        )

        guest.update_contact(full_name=cmd.full_name, email=cmd.email, phone=cmd.phone)
        if cmd.rsvp_status is not None:
            # Use the domain method for RSVP status
            guest.update_rsvp(RSVPStatus(cmd.rsvp_status))
        if cmd.dietary_restrictions is not None:
            # Use the domain method to ensure deduplication
            guest.update_dietary_restrictions(
                [DietaryRestriction(r) for r in cmd.dietary_restrictions]
            )
        if cmd.plus_one is not None:
            guest.set_plus_one(cmd.plus_one)
        if cmd.table_assignment is not None:
            guest.assign_table(cmd.table_assignment)
        if cmd.notes is not None:
            guest.update_notes(cmd.notes)
        saved = self.guest_repo.save(guest)
        return to_guest_dto(saved)

    def delete_guest(self, cmd: DeleteGuestCommand) -> None:
        """Delete a guest. OWNER or co_planner with MANAGE_GUESTS."""
        guest = self.guest_repo.get_by_id(cmd.guest_id)
        if not guest:
            raise GuestNotFound("Guest not found")
        if guest.event_id != cmd.event_id:
            raise AuthorizationError("Guest does not belong to this event.")
        require_write_access_for_event(
            event_repo=self.event_repo,
            event_id=cmd.event_id,
            actor_id=cmd.actor_id,
            collaborator_repo=self.collaborator_repo,
        )
        self.guest_repo.delete(cmd.guest_id)
