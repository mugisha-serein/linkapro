"""Event command handlers.

No DRAFT status exists. All events are created as ACTIVE.
"""

import logging
import uuid

from application.events.event.commands import (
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
    require_capability,
    require_owner_for_event,
    require_write_access_for_event,
)
from domain.events.collaboration.value_objects import Capability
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
        """Create a new ACTIVE event."""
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

    # ── Complete ──────────────────────────────────────────────────

    def complete_event(self, cmd: CompleteEventCommand) -> EventDTO:
        """Complete an ACTIVE event → COMPLETED.  OWNER only."""
        require_owner_for_event(
            event_repo=self.event_repo,
            event_id=cmd.event_id,
            actor_id=cmd.actor_id,
        )
        event = self.event_repo.get_by_id(cmd.event_id)
        if not event:
            raise EventNotFound("Event not found")
        event.complete()
        saved = self.event_repo.save(event)
        self._dispatch_events(event)
        return to_event_dto(saved)

    # ── Cancel ────────────────────────────────────────────────────

    def cancel_event(self, cmd: CancelEventCommand) -> EventDTO:
        """Cancel an ACTIVE event → CANCELLED.  OWNER only."""
        require_owner_for_event(
            event_repo=self.event_repo,
            event_id=cmd.event_id,
            actor_id=cmd.actor_id,
        )
        event = self.event_repo.get_by_id(cmd.event_id)
        if not event:
            raise EventNotFound("Event not found")
        # Defence-in-depth: verify MANAGE_LIFECYCLE capability
        require_capability(
            capability=Capability.MANAGE_LIFECYCLE,
            event_planner_id=event.planner_id,
            actor_id=cmd.actor_id,
            event_id=cmd.event_id,
        )
        event.cancel()
        saved = self.event_repo.save(event)
        self._dispatch_events(event)
        return to_event_dto(saved)

    # ── Archive ───────────────────────────────────────────────────

    def archive_event(self, cmd: ArchiveEventCommand) -> EventDTO:
        """Archive a COMPLETED event → ARCHIVED.  OWNER only."""
        require_owner_for_event(
            event_repo=self.event_repo,
            event_id=cmd.event_id,
            actor_id=cmd.actor_id,
        )
        event = self.event_repo.get_by_id(cmd.event_id)
        if not event:
            raise EventNotFound("Event not found")
        event.archive()
        saved = self.event_repo.save(event)
        self._dispatch_events(event)
        return to_event_dto(saved)

    # ── Delete ────────────────────────────────────────────────────

    def delete_event(self, cmd: DeleteEventCommand) -> None:
        """Soft-delete an ACTIVE event."""
        require_owner_for_event(
            event_repo=self.event_repo,
            event_id=cmd.event_id,
            actor_id=cmd.actor_id,
        )
        event = self.event_repo.get_by_id(cmd.event_id)
        if not event:
            raise EventNotFound("Event not found")
        # Defence-in-depth: verify DELETE_EVENT capability
        require_capability(
            capability=Capability.DELETE_EVENT,
            event_planner_id=event.planner_id,
            actor_id=cmd.actor_id,
            event_id=cmd.event_id,
        )
        event.soft_delete()
        self.event_repo.save(event)
        self._dispatch_events(event)

    # ── Restore ───────────────────────────────────────────────────

    def restore_event(self, cmd: RestoreEventCommand) -> EventDTO:
        """Restore a soft-deleted ACTIVE event."""
        require_owner_for_event(
            event_repo=self.event_repo,
            event_id=cmd.event_id,
            actor_id=cmd.actor_id,
        )
        event = self.event_repo.get_by_id(cmd.event_id)
        if not event:
            raise EventNotFound("Event not found")
        # Defence-in-depth: verify RESTORE_EVENT capability
        require_capability(
            capability=Capability.RESTORE_EVENT,
            event_planner_id=event.planner_id,
            actor_id=cmd.actor_id,
            event_id=cmd.event_id,
        )
        event.restore()
        saved = self.event_repo.save(event)
        self._dispatch_events(event)
        return to_event_dto(saved)

    # ── Clone ─────────────────────────────────────────────────────

    def clone_event(self, cmd: CloneEventCommand) -> EventDTO:
        """Clone an event into a new ACTIVE event."""
        source = self.event_repo.get_by_id(cmd.event_id)
        if not source:
            raise EventNotFound("Source event not found")
        require_owner_for_event(
            event_repo=self.event_repo,
            event_id=cmd.event_id,
            actor_id=cmd.actor_id,
        )
        # Defence-in-depth: verify CLONE_EVENT capability
        require_capability(
            capability=Capability.CLONE_EVENT,
            event_planner_id=source.planner_id,
            actor_id=cmd.actor_id,
            event_id=cmd.event_id,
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
        """Generic status transition — OWNER only."""
        require_owner_for_event(
            event_repo=self.event_repo,
            event_id=cmd.event_id,
            actor_id=cmd.actor_id,
        )
        event = self.event_repo.get_by_id(cmd.event_id)
        if not event:
            raise EventNotFound("Event not found")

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
        for domain_event in event.pull_events():
            self.event_dispatcher.dispatch(domain_event)
