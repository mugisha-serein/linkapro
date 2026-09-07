"""Comprehensive clone handler — clones an event with all child resources.

This handler orchestrates the full clone operation INSIDE a single
transaction (UoW):

1. Clone the Event aggregate (domain)
2. Clone Checklists + Items (through repositories)
3. Clone BudgetLines (through repositories)
4. Clone GuestEntries (through repositories)
5. Clone TimelineBlocks (through repositories, date-shifted)
6. Generate workspace (through WorkspaceGenerationPort — NOT Interface)
7. Record activity log
8. Dispatch domain events / outbox

If ANY step fails the entire clone is rolled back — no partial data.

All child-resource cloning goes through domain entities + repository
save() — never direct ORM mutation from Interface.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from datetime import date
from typing import Protocol

from application.events.shared.authorization import require_owner_for_event
from application.events.shared.ports import ActivityLogPort, WorkspaceGenerationPort
from domain.events.collaboration.interfaces import CollaboratorRepository
from domain.events.event.errors import EventNotFound
from domain.events.event.interfaces import IEventRepository

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class CloneEventFullCommand:
    """Full clone command with child-resource options."""

    event_id: uuid.UUID
    actor_id: uuid.UUID
    name: str | None = None
    event_date: date | None = None


class CloneEventHandler:
    """Handles full event cloning including child resources.

    This handler is the ONLY authorized code path for cloning events.
    Interface views must delegate to this handler — never clone directly.

    The handler manages its own UoW (transaction boundary).  The caller
    does NOT need to wrap this in ``get_unit_of_work()``.
    """

    def __init__(
        self,
        event_repo: IEventRepository,
        checklist_repo,
        checklist_item_repo,
        budget_repo,
        guest_repo,
        timeline_repo,
        collaborator_repo: CollaboratorRepository | None = None,
        event_dispatcher=None,
        workspace_generator: WorkspaceGenerationPort | None = None,
        activity_logger: ActivityLogPort | None = None,
        unit_of_work=None,
    ):
        self.event_repo = event_repo
        self.checklist_repo = checklist_repo
        self.checklist_item_repo = checklist_item_repo
        self.budget_repo = budget_repo
        self.guest_repo = guest_repo
        self.timeline_repo = timeline_repo
        self.collaborator_repo = collaborator_repo
        self.event_dispatcher = event_dispatcher
        self.workspace_generator = workspace_generator
        self.activity_logger = activity_logger
        self._uow_factory = unit_of_work

    def clone_event(self, cmd: CloneEventFullCommand) -> dict:
        """Clone an event with all child resources inside a single UoW.

        Returns a dict with the new event ID and status.
        Raises EventNotFound or AuthorizationError on failure.
        If any step fails the entire clone is rolled back.
        """
        # Lazy-import UoW to avoid circular dependency at module level.
        if self._uow_factory is None:
            from application.events.shared.transaction import EventUnitOfWorkImpl
            self._uow_factory = EventUnitOfWorkImpl

        with self._uow_factory() as uow:
            result = self._do_clone(cmd)
            uow.commit()

        return result

    def _do_clone(self, cmd: CloneEventFullCommand) -> dict:
        """Perform the clone logic — called inside a UoW."""
        from domain.events.event.entity import Event

        # 1. Load source event
        source = self.event_repo.get_by_id(cmd.event_id)
        if not source:
            raise EventNotFound("Source event not found")
        if source.is_deleted:
            raise EventNotFound("Source event not found")

        # 2. Authorize — OWNER only
        require_owner_for_event(
            event_repo=self.event_repo,
            event_id=cmd.event_id,
            actor_id=cmd.actor_id,
        )

        # 3. Clone the Event aggregate through domain
        new_event = Event.clone_from(
            source,
            new_id=uuid.uuid4(),
            planner_id=cmd.actor_id,
            name=cmd.name,
            event_date=cmd.event_date,
        )
        saved_event = self.event_repo.save(new_event)

        # Calculate date shift for timeline blocks
        new_date = saved_event.event_date
        source_date = source.event_date
        date_delta = new_date - source_date

        # 4. Clone checklists + items through repositories
        self._clone_checklists(source.id, saved_event.id)

        # 5. Clone budget lines through repositories
        self._clone_budget(source.id, saved_event.id)

        # 6. Clone guest entries through repositories
        self._clone_guests(source.id, saved_event.id)

        # 7. Clone timeline blocks (date-shifted) through repositories
        self._clone_timeline(source.id, saved_event.id, date_delta)

        # 8. Generate workspace through the port (NO Interface import)
        if self.workspace_generator is not None:
            self.workspace_generator.generate_for_event(saved_event.id)

        # 9. Record activity log through infrastructure
        self._log_clone_activity(saved_event, source, cmd.actor_id)

        # 10. Dispatch domain events (outbox writes happen inside UoW)
        if self.event_dispatcher:
            for domain_event in saved_event.pull_events():
                self.event_dispatcher.dispatch(domain_event)

        return {
            "id": str(saved_event.id),
            "name": saved_event.name,
            "event_type": saved_event.event_type,
            "event_date": str(saved_event.event_date),
            "status": saved_event.status.value,
        }

    def _clone_checklists(self, source_event_id: uuid.UUID, new_event_id: uuid.UUID) -> None:
        """Clone all checklists and their items from source to new event."""
        from domain.events.checklists.entity import Checklist
        from domain.events.checklists.item import ChecklistItem
        from domain.events.checklists.value_objects import ChecklistPriority

        checklists = self.checklist_repo.list_by_event(source_event_id)
        for cl in checklists:
            new_cl = Checklist(
                id=uuid.uuid4(),
                event_id=new_event_id,
                name=cl.name,
                due_date=cl.due_date,
                priority=cl.priority,
                assigned_to=cl.assigned_to,
                category=cl.category,
            )
            saved_cl = self.checklist_repo.save(new_cl)

            # Clone items
            items = self.checklist_item_repo.list_by_checklist(cl.id)
            for item in items:
                new_item = ChecklistItem(
                    id=uuid.uuid4(),
                    checklist_id=saved_cl.id,
                    description=item.description,
                    assigned_to=item.assigned_to,
                    order=item.order,
                )
                self.checklist_item_repo.save(new_item)

    def _clone_budget(self, source_event_id: uuid.UUID, new_event_id: uuid.UUID) -> None:
        """Clone all budget lines from source to new event."""
        from domain.events.budget.entity import BudgetLine

        lines = self.budget_repo.list_by_event(source_event_id)
        for bl in lines:
            new_line = BudgetLine(
                id=uuid.uuid4(),
                event_id=new_event_id,
                category=bl.category,
                description=bl.description,
                estimated_cost=bl.estimated_cost,
                notes=bl.notes,
            )
            self.budget_repo.save(new_line)

    def _clone_guests(self, source_event_id: uuid.UUID, new_event_id: uuid.UUID) -> None:
        """Clone all guest entries from source to new event (RSVP reset)."""
        from domain.events.guests.entity import GuestEntry

        guests = self.guest_repo.list_by_event(source_event_id)
        for g in guests:
            new_guest = GuestEntry(
                id=uuid.uuid4(),
                event_id=new_event_id,
                full_name=g.full_name,
                email=g.email,
                phone=g.phone,
                dietary_restrictions=g.dietary_restrictions,
                plus_one=g.plus_one,
                notes=g.notes,
            )
            self.guest_repo.save(new_guest)

    def _clone_timeline(
        self,
        source_event_id: uuid.UUID,
        new_event_id: uuid.UUID,
        date_delta,
    ) -> None:
        """Clone all timeline blocks (date-shifted) from source to new event."""
        from domain.events.timeline.entity import TimelineBlock

        blocks = self.timeline_repo.list_by_event(source_event_id)
        for blk in blocks:
            new_block = TimelineBlock(
                id=uuid.uuid4(),
                event_id=new_event_id,
                title=blk.title,
                start_time=blk.start_time + date_delta,
                end_time=blk.end_time + date_delta,
                description=blk.description,
                location=blk.location,
                order=blk.order,
            )
            self.timeline_repo.save(new_block)

    def _log_clone_activity(self, new_event, source, actor_id: uuid.UUID) -> None:
        """Record the clone activity through the ActivityLogPort."""
        if self.activity_logger is not None:
            self.activity_logger.log(
                event_id=new_event.id,
                actor_id=actor_id,
                action="event_cloned",
                entity_type="event",
                entity_id=new_event.id,
                details={
                    "source_event_id": str(source.id),
                    "source_event_name": source.name,
                },
            )
