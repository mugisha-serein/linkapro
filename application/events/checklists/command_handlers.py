"""Checklist command handlers for the event planning application layer."""

import uuid

from application.events.checklists.commands import (
    AddChecklistItemCommand,
    CompleteChecklistCommand,
    CreateChecklistCommand,
    DeleteChecklistCommand,
    DeleteChecklistItemCommand,
    UpdateChecklistCommand,
    UpdateChecklistItemCommand,
)
from application.events.checklists.dtos import ChecklistDTO, ChecklistItemDTO
from application.events.checklists.mappers import to_checklist_dto, to_checklist_item_dto
from application.events.shared.authorization import (
    AuthorizationError,
    require_owner_for_event,
    require_write_access_for_event,
)
from domain.events.checklists.category_resolver import resolve_category
from domain.events.checklists.entity import Checklist
from domain.events.checklists.errors import (
    ChecklistCompletedError,
    ChecklistNotFound,
    ChecklistNotDeletable,
)
from domain.events.checklists.events import (
    ChecklistCategoryDetermined,
    ChecklistCompleted,
    ChecklistCreated,
    ChecklistDeleted,
    ChecklistMarkedOverdue,
    ChecklistUpdated,
)
from domain.events.checklists.interfaces import (
    IChecklistItemRepository,
    IChecklistRepository,
)
from domain.events.checklists.item import ChecklistItem
from domain.events.checklists.value_objects import (
    ChecklistCategory,
    ChecklistItemStatus,
    ChecklistPriority,
)
from domain.events.collaboration.interfaces import CollaboratorRepository
from domain.events.event.errors import EventNotFound
from domain.events.event.interfaces import IEventRepository
from domain.shared.utils import utc_now


class ChecklistCommandHandlers:
    def __init__(
        self,
        checklist_repo: IChecklistRepository,
        checklist_item_repo: IChecklistItemRepository,
        event_dispatcher,
        event_repo: IEventRepository | None = None,
        collaborator_repo: CollaboratorRepository | None = None,
    ):
        self.checklist_repo = checklist_repo
        self.checklist_item_repo = checklist_item_repo
        self.event_dispatcher = event_dispatcher
        self.event_repo = event_repo
        self.collaborator_repo = collaborator_repo

    def create_checklist(self, cmd: CreateChecklistCommand) -> ChecklistDTO:
        require_write_access_for_event(
            event_repo=self.event_repo,
            event_id=cmd.event_id,
            actor_id=cmd.actor_id,
            collaborator_repo=self.collaborator_repo,
        )

        # Resolve category deterministically if not provided
        resolved_category = resolve_category(cmd.name, cmd.category)

        checklist = Checklist(
            id=uuid.uuid4(),
            event_id=cmd.event_id,
            name=cmd.name,
            due_date=cmd.due_date,
            priority=ChecklistPriority(cmd.priority),
            assigned_to=cmd.assigned_to,
            category=resolved_category,
        )
        saved = self.checklist_repo.save(checklist)

        # Dispatch domain events
        self.event_dispatcher.dispatch(
            ChecklistCreated(
                checklist_id=saved.id, event_id=saved.event_id, occurred_at=utc_now()
            )
        )
        self.event_dispatcher.dispatch(
            ChecklistCategoryDetermined(
                checklist_id=saved.id,
                event_id=saved.event_id,
                category=saved.category.value,
                occurred_at=utc_now(),
            )
        )

        return to_checklist_dto(saved)

    def update_checklist(self, cmd: UpdateChecklistCommand) -> ChecklistDTO:
        checklist = self.checklist_repo.get_by_id(cmd.checklist_id)
        if not checklist:
            raise ChecklistNotFound("Checklist not found")
        if checklist.event_id != cmd.event_id:
            raise AuthorizationError("Checklist does not belong to this event.")
        require_write_access_for_event(
            event_repo=self.event_repo,
            event_id=cmd.event_id,
            actor_id=cmd.actor_id,
            collaborator_repo=self.collaborator_repo,
        )

        if cmd.name is not None:
            checklist.rename(cmd.name)

        priority = ChecklistPriority(cmd.priority) if cmd.priority else None
        category = ChecklistCategory(cmd.category) if cmd.category else None

        # If category is removed during edit, re-run system determination
        if cmd.category is None and cmd.name is not None:
            resolved = resolve_category(cmd.name, None)
            category = resolved
        elif cmd.category is None and cmd.name is None:
            # Category omitted and name unchanged — re-resolve with current name
            resolved = resolve_category(checklist.name, None)
            category = resolved

        checklist.update_metadata(
            due_date=cmd.due_date,
            priority=priority,
            assigned_to=cmd.assigned_to,
            category=category,
        )
        saved = self.checklist_repo.save(checklist)

        self.event_dispatcher.dispatch(
            ChecklistUpdated(
                checklist_id=saved.id,
                event_id=saved.event_id,
                occurred_at=utc_now(),
            )
        )

        return to_checklist_dto(saved)

    def complete_checklist(self, cmd: CompleteChecklistCommand) -> ChecklistDTO:
        """Mark a checklist as completed."""
        checklist = self.checklist_repo.get_by_id(cmd.checklist_id)
        if not checklist:
            raise ChecklistNotFound("Checklist not found")
        if checklist.event_id != cmd.event_id:
            raise AuthorizationError("Checklist does not belong to this event.")
        require_write_access_for_event(
            event_repo=self.event_repo,
            event_id=cmd.event_id,
            actor_id=cmd.actor_id,
            collaborator_repo=self.collaborator_repo,
        )

        checklist.complete(actor_id=cmd.actor_id)
        saved = self.checklist_repo.save(checklist)

        self.event_dispatcher.dispatch(
            ChecklistCompleted(
                checklist_id=saved.id,
                event_id=saved.event_id,
                completed_by=cmd.actor_id,
                occurred_at=utc_now(),
            )
        )

        return to_checklist_dto(saved)

    def mark_checklist_overdue(self, checklist_id: uuid.UUID) -> ChecklistDTO | None:
        """Mark a checklist as overdue (background worker operation).

        Called by the overdue detection background task.
        Idempotent — already-overdue or completed checklists are skipped.
        """
        checklist = self.checklist_repo.get_by_id(checklist_id)
        if not checklist:
            return None

        if checklist.is_deleted:
            return None

        before_status = checklist.status
        checklist.mark_overdue()

        # Idempotent: only dispatch if status actually changed
        if checklist.status != before_status:
            saved = self.checklist_repo.save(checklist)
            self.event_dispatcher.dispatch(
                ChecklistMarkedOverdue(
                    checklist_id=saved.id,
                    event_id=saved.event_id,
                    occurred_at=utc_now(),
                )
            )
            return to_checklist_dto(saved)
        return None

    def add_checklist_item(self, cmd: AddChecklistItemCommand) -> ChecklistItemDTO:
        # Verify checklist exists and belongs to the event
        checklist = self.checklist_repo.get_by_id(cmd.checklist_id)
        if not checklist:
            raise ChecklistNotFound("Checklist not found")
        if checklist.event_id != cmd.event_id:
            raise AuthorizationError("Checklist does not belong to this event.")
        require_write_access_for_event(
            event_repo=self.event_repo,
            event_id=cmd.event_id,
            actor_id=cmd.actor_id,
            collaborator_repo=self.collaborator_repo,
        )

        existing = self.checklist_item_repo.list_by_checklist(cmd.checklist_id)
        max_order = max([i.order for i in existing], default=-1)
        item = ChecklistItem(
            id=uuid.uuid4(),
            checklist_id=cmd.checklist_id,
            description=cmd.description,
            due_date=cmd.due_date,
            assigned_to=cmd.assigned_to,
            order=max_order + 1,
        )
        saved = self.checklist_item_repo.save(item)
        return to_checklist_item_dto(saved)

    def update_checklist_item(
        self, cmd: UpdateChecklistItemCommand
    ) -> ChecklistItemDTO:
        item = self.checklist_item_repo.get_by_id(cmd.item_id)
        if not item:
            raise ChecklistNotFound("Checklist item not found")
        # Verify parent checklist belongs to the event
        checklist = self.checklist_repo.get_by_id(item.checklist_id)
        if not checklist or checklist.event_id != cmd.event_id:
            raise AuthorizationError("Checklist item does not belong to this event.")
        require_write_access_for_event(
            event_repo=self.event_repo,
            event_id=cmd.event_id,
            actor_id=cmd.actor_id,
            collaborator_repo=self.collaborator_repo,
        )

        if cmd.description is not None or cmd.due_date is not None:
            item.update(description=cmd.description, due_date=cmd.due_date)
        if cmd.status is not None:
            target = ChecklistItemStatus(cmd.status)
            if target != item.status:
                _DISPATCH = {
                    ChecklistItemStatus.COMPLETED: item.mark_completed,
                    ChecklistItemStatus.IN_PROGRESS: item.mark_in_progress,
                    ChecklistItemStatus.BLOCKED: item.mark_blocked,
                    ChecklistItemStatus.PENDING: item.unblock,
                }
                _DISPATCH[target]()
        if cmd.assigned_to is not None:
            item.assigned_to = cmd.assigned_to
        saved = self.checklist_item_repo.save(item)
        return to_checklist_item_dto(saved)

    def delete_checklist(self, cmd: DeleteChecklistCommand) -> None:
        """Soft-delete a checklist. Only unfinished checklists can be deleted."""
        checklist = self.checklist_repo.get_by_id(cmd.checklist_id)
        if not checklist:
            raise ChecklistNotFound("Checklist not found")
        if checklist.event_id != cmd.event_id:
            raise AuthorizationError("Checklist does not belong to this event.")
        require_write_access_for_event(
            event_repo=self.event_repo,
            event_id=cmd.event_id,
            actor_id=cmd.actor_id,
            collaborator_repo=self.collaborator_repo,
        )

        checklist.soft_delete()
        saved = self.checklist_repo.save(checklist)

        self.event_dispatcher.dispatch(
            ChecklistDeleted(
                checklist_id=saved.id,
                event_id=saved.event_id,
                occurred_at=utc_now(),
            )
        )

    def delete_checklist_item(self, cmd: DeleteChecklistItemCommand) -> None:
        """Delete a checklist item."""
        item = self.checklist_item_repo.get_by_id(cmd.item_id)
        if not item:
            raise ChecklistNotFound("Checklist item not found")
        checklist = self.checklist_repo.get_by_id(item.checklist_id)
        if not checklist or checklist.event_id != cmd.event_id:
            raise AuthorizationError("Checklist item does not belong to this event.")
        require_write_access_for_event(
            event_repo=self.event_repo,
            event_id=cmd.event_id,
            actor_id=cmd.actor_id,
            collaborator_repo=self.collaborator_repo,
        )
        self.checklist_item_repo.delete(cmd.item_id)
