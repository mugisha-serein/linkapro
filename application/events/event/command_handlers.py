"""Event-only command handlers for the event planning application layer.

Each handler follows the same pattern:
1. Load the event
2. Verify existence
3. Verify actor authorization
4. Call the sanctioned Domain method
5. Save through repository
6. Handle domain events using the existing UoW/outbox architecture
7. Return EventDTO
8. Never return a Domain Event entity to Interface
"""

import logging
import uuid

from application.events.event.commands import (
    ActivateEventCommand,
    ArchiveEventCommand,
    CancelEventCommand,
    CloneEventCommand,
    CompleteEventCommand,
    CreateEventCommand,
    DeleteEventCommand,
    RestoreEventCommand,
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

    # ── Create ────────────────────────────────────────────────────

    def create_event(self, cmd: CreateEventCommand) -> EventDTO:
        """Create a new event. Ownership is derived from actor_id."""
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

    # ── Update ────────────────────────────────────────────────────

    def update_event(self, cmd: UpdateEventCommand) -> EventDTO:
        """Update event business details."""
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

    # ── Activate ──────────────────────────────────────────────────

    def activate_event(self, cmd: ActivateEventCommand) -> EventDTO:
        """Activate a DRAFT event → ACTIVE."""
        event = self._load_and_authorize_write(cmd.event_id, cmd.actor_id)
        event.activate()
        saved = self.event_repo.save(event)
        self._dispatch_events(event)
        return to_event_dto(saved)

    # ── Complete ──────────────────────────────────────────────────

    def complete_event(self, cmd: CompleteEventCommand) -> EventDTO:
        """Complete an ACTIVE event → COMPLETED."""
        event = self._load_and_authorize_write(cmd.event_id, cmd.actor_id)
        event.complete()
        saved = self.event_repo.save(event)
        self._dispatch_events(event)
        return to_event_dto(saved)

    # ── Cancel ────────────────────────────────────────────────────

    def cancel_event(self, cmd: CancelEventCommand) -> EventDTO:
        """Cancel a DRAFT event → CANCELLED."""
        event = self._load_and_authorize_write(cmd.event_id, cmd.actor_id)
        event.cancel()
        saved = self.event_repo.save(event)
        self._dispatch_events(event)
        return to_event_dto(saved)

    # ── Archive ───────────────────────────────────────────────────

    def archive_event(self, cmd: ArchiveEventCommand) -> EventDTO:
        """Archive a COMPLETED event → ARCHIVED."""
        event = self._load_and_authorize_write(cmd.event_id, cmd.actor_id)
        event.archive()
        saved = self.event_repo.save(event)
        self._dispatch_events(event)
        return to_event_dto(saved)

    # ── Delete ────────────────────────────────────────────────────

    def delete_event(self, cmd: DeleteEventCommand) -> None:
        """Soft-delete a DRAFT event.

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

    # ── Restore ───────────────────────────────────────────────────

    def restore_event(self, cmd: RestoreEventCommand) -> EventDTO:
        """Restore a soft-deleted DRAFT event."""
        require_owner_for_event(
            event_repo=self.event_repo,
            event_id=cmd.event_id,
            actor_id=cmd.actor_id,
        )
        event = self.event_repo.get_by_id(cmd.event_id)
        if not event:
            raise EventNotFound("Event not found")
        event.restore()
        saved = self.event_repo.save(event)
        self._dispatch_events(event)
        return to_event_dto(saved)

    # ── Clone ─────────────────────────────────────────────────────

    def clone_event(self, cmd: CloneEventCommand) -> EventDTO:
        """Clone an event into a new DRAFT event.

        The clone gets a new UUID, the authenticated actor as owner,
        DRAFT status, and business details from the source.
        Deleted source events cannot be cloned.
        """
        source = self.event_repo.get_by_id(cmd.event_id)
        if not source:
            raise EventNotFound("Source event not found")
        require_owner_for_event(
            event_repo=self.event_repo,
            event_id=cmd.event_id,
            actor_id=cmd.actor_id,
        )
        if source.is_deleted:
            raise EventNotFound("Source event not found")
        new_event = Event.clone_from(
            source,
            new_id=uuid.uuid4(),
            planner_id=cmd.actor_id,
            name=cmd.name,
            event_date=cmd.event_date,
        )
        saved = self.event_repo.save(new_event)
        self._dispatch_events(new_event)
        return to_event_dto(saved)

    # ── Legacy generic transition (bulk-status compat) ─────────────

    def transition_status(self, cmd: TransitionEventStatusCommand) -> EventDTO:
        """Generic status transition — kept for bulk-status endpoint compatibility."""
        event = self._load_and_authorize_write(cmd.event_id, cmd.actor_id)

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

    # ── Internal helpers ──────────────────────────────────────────

    def _load_and_authorize_write(
        self, event_id: uuid.UUID, actor_id: uuid.UUID
    ) -> Event:
        """Load event, verify existence, verify write authorization."""
        event = self.event_repo.get_by_id(event_id)
        if not event:
            raise EventNotFound("Event not found")
        require_write_access_for_event(
            event_repo=self.event_repo,
            event_id=event_id,
            actor_id=actor_id,
            collaborator_repo=self.collaborator_repo,
        )
        return event

    def _dispatch_events(self, event: Event) -> None:
        """Dispatch domain events recorded by the aggregate.

        Callers MUST invoke this inside a transaction.atomic() block
        for the outbox to provide reliable persistence/publication
        consistency.
        """
        for domain_event in event.pull_events():
            self.event_dispatcher.dispatch(domain_event)
