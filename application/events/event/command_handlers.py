"""Event-only command handlers for the event planning application layer."""

import logging
import uuid

from application.events.event.commands import (
    CreateEventCommand,
    DeleteEventCommand,
    TransitionEventStatusCommand,
    UpdateEventCommand,
)
from application.events.event.dtos import EventDTO
from application.events.event.mappers import to_event_dto
from application.events.shared.authorization import (
    AuthorizationError,
    require_owner_for_event,
    require_write_access_for_event,
)
from domain.events.collaboration.interfaces import CollaboratorRepository
from domain.events.event.entity import Event
from domain.events.event.errors import (
    EventNotFound,
    InvalidEventDetails,
)
from domain.events.event.interfaces import IEventRepository
from domain.events.event.status import EventStatus
from domain.events.event.value_objects import EventType

logger = logging.getLogger(__name__)


class EventCommandHandlers:
    def __init__(
        self,
        event_repo: IEventRepository,
        event_dispatcher,
        collaborator_repo: CollaboratorRepository | None = None,
    ):
        self.event_repo = event_repo
        self.event_dispatcher = event_dispatcher
        self.collaborator_repo = collaborator_repo

    def create_event(self, cmd: CreateEventCommand) -> EventDTO:
        # Ownership is derived from actor_id — no client-supplied planner_id.
        event = Event.create(
            id=uuid.uuid4(),
            planner_id=cmd.actor_id,
            name=cmd.name,
            event_type=EventType.from_value(cmd.event_type),
            event_date=cmd.event_date,
            venue=cmd.venue,
            country=cmd.country,
            currency=cmd.currency,
            expected_guests=cmd.expected_guests,
            total_budget=cmd.total_budget,
        )
        saved = self.event_repo.save(event)
        self._dispatch_events(event)
        return to_event_dto(saved)

    def update_event(self, cmd: UpdateEventCommand) -> EventDTO:
        event = self.event_repo.get_by_id(cmd.event_id)
        if not event:
            raise EventNotFound("Event not found")
        require_write_access_for_event(
            event_repo=self.event_repo,
            event_id=cmd.event_id,
            actor_id=cmd.actor_id,
            collaborator_repo=self.collaborator_repo,
        )
        event.update_details(
            name=cmd.name,
            event_type=EventType.from_value(cmd.event_type)
            if cmd.event_type is not None
            else None,
            event_date=cmd.event_date,
            venue=cmd.venue,
            country=cmd.country,
            currency=cmd.currency,
            expected_guests=cmd.expected_guests,
            total_budget=cmd.total_budget,
        )
        saved = self.event_repo.save(event)
        self._dispatch_events(event)
        return to_event_dto(saved)

    def transition_status(self, cmd: TransitionEventStatusCommand) -> EventDTO:
        event = self.event_repo.get_by_id(cmd.event_id)
        if not event:
            raise EventNotFound("Event not found")
        require_write_access_for_event(
            event_repo=self.event_repo,
            event_id=cmd.event_id,
            actor_id=cmd.actor_id,
            collaborator_repo=self.collaborator_repo,
        )

        try:
            target = EventStatus(cmd.target_status)
        except ValueError:
            raise InvalidEventDetails(
                f"Invalid status: {cmd.target_status!r}. "
                f"Valid statuses: {[s.value for s in EventStatus]}"
            )

        event.transition_status(target)
        saved = self.event_repo.save(event)
        self._dispatch_events(event)
        return to_event_dto(saved)

    def delete_event(self, cmd: DeleteEventCommand) -> None:
        """Soft-delete an event through the domain aggregate.

        Only the event owner can delete — co-planners are not permitted.
        """
        require_owner_for_event(
            event_repo=self.event_repo,
            event_id=cmd.event_id,
            actor_id=cmd.actor_id,
        )
        event = self.event_repo.get_by_id(cmd.event_id)
        if not event:
            raise EventNotFound("Event not found")
        event.soft_delete()
        self.event_repo.save(event)
        self._dispatch_events(event)

    # ── Internal helpers ──────────────────────────────────────────

    def _dispatch_events(self, event: Event) -> None:
        """Dispatch domain events recorded by the aggregate.

        Callers MUST invoke this inside a transaction.atomic() block
        for the outbox to provide reliable persistence/publication
        consistency.
        """
        for domain_event in event.pull_events():
            self.event_dispatcher.dispatch(domain_event)
