"""Event-only command handlers for the event planning application layer."""

import uuid

from application.events.event.commands import (
    CreateEventCommand,
    TransitionEventStatusCommand,
    UpdateEventCommand,
)
from application.events.event.dtos import EventDTO
from domain.events.event.entity import Event
from domain.events.event.errors import EventNotFound
from domain.events.event.interfaces import IEventRepository
from domain.events.event.value_objects import EventType
from domain.shared.utils import utc_now


class EventCommandHandlers:
    def __init__(self, event_repo: IEventRepository, event_dispatcher):
        self.event_repo = event_repo
        self.event_dispatcher = event_dispatcher

    def create_event(self, cmd: CreateEventCommand) -> EventDTO:
        event = Event.create(
            id=uuid.uuid4(),
            planner_id=cmd.planner_id,
            name=cmd.name,
            event_type=EventType(cmd.event_type),
            event_date=cmd.event_date,
            venue=cmd.venue,
            expected_guests=cmd.expected_guests,
            total_budget=cmd.total_budget,
        )
        saved = self.event_repo.save(event)
        # Dispatch domain events recorded by the aggregate.
        for domain_event in event.pull_events():
            self.event_dispatcher.dispatch(domain_event)
        return self._to_event_dto(saved)

    def update_event(self, cmd: UpdateEventCommand) -> EventDTO:
        event = self.event_repo.get_by_id(cmd.event_id)
        if not event:
            raise EventNotFound("Event not found")
        event.update_details(
            name=cmd.name,
            event_type=EventType(cmd.event_type)
            if cmd.event_type is not None
            else None,
            event_date=cmd.event_date,
            venue=cmd.venue,
            expected_guests=cmd.expected_guests,
            total_budget=cmd.total_budget,
        )
        saved = self.event_repo.save(event)
        return self._to_event_dto(saved)

    def transition_status(self, cmd: TransitionEventStatusCommand) -> EventDTO:
        event = self.event_repo.get_by_id(cmd.event_id)
        if not event:
            raise EventNotFound("Event not found")
        from domain.events.event.errors import InvalidEventDetails
        from domain.events.event.status import EventStatus, validate_transition

        try:
            target = EventStatus(cmd.target_status)
        except ValueError:
            raise InvalidEventDetails(
                f"Invalid status: {cmd.target_status!r}. "
                f"Valid statuses: {[s.value for s in EventStatus]}"
            )
        validate_transition(event.status, target)
        event.status = target
        event.updated_at = utc_now()
        saved = self.event_repo.save(event)
        return self._to_event_dto(saved)

    @staticmethod
    def _to_event_dto(
        e: Event, vendors_count: int = 0, progress_percent: float = 0.0
    ) -> EventDTO:
        return EventDTO(
            id=e.id,
            planner_id=e.planner_id,
            name=e.name,
            event_type=e.event_type.value,
            event_date=e.event_date,
            venue=e.venue,
            expected_guests=e.expected_guests,
            total_budget=float(e.total_budget.amount),
            created_at=e.created_at,
            updated_at=e.updated_at,
            status=getattr(e, "status", "active"),
            vendors_count=vendors_count,
            progress_percent=progress_percent,
        )
