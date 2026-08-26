"""Comprehensive application-layer checklist tests.

Covers:
- CreateChecklist with category resolution
- CompleteChecklist authorization and domain events
- DeleteChecklist (soft delete)
- UpdateChecklist overdue→pending transition
- mark_checklist_overdue idempotent operation
- Authorization: cross-event, cross-planner attacks
- DTO-only return values
- Event dispatch on mutation only
- No dispatch on failed mutation
"""

import uuid
from datetime import date, timedelta
from unittest.mock import Mock, call

import pytest

from application.events.checklists.command_handlers import ChecklistCommandHandlers
from application.events.checklists.commands import (
    AddChecklistItemCommand,
    CompleteChecklistCommand,
    CreateChecklistCommand,
    DeleteChecklistCommand,
    DeleteChecklistItemCommand,
    UpdateChecklistCommand,
    UpdateChecklistItemCommand,
)
from application.events.checklists.dtos import ChecklistDTO
from application.events.checklists.mappers import to_checklist_dto
from application.events.shared.authorization import AuthorizationError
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
from domain.events.checklists.item import ChecklistItem
from domain.events.checklists.value_objects import (
    ChecklistCategory,
    ChecklistItemStatus,
    ChecklistPriority,
    ChecklistStatus,
)
from domain.events.event.entity import Event
from domain.events.event.value_objects import EventType


# ── Helpers ─────────────────────────────────────────────────────────


def _event(event_id=None, planner_id=None) -> Event:
    return Event(
        id=event_id or uuid.uuid4(),
        planner_id=planner_id or uuid.uuid4(),
        name="Original Event",
        event_type=EventType.CORPORATE,
        event_date=date(2030, 5, 1),
    )


def _checklist(checklist_id=None, event_id=None, **kwargs) -> Checklist:
    defaults = dict(
        id=checklist_id or uuid.uuid4(),
        event_id=event_id or uuid.uuid4(),
        name="Planning",
        due_date=date(2030, 6, 1),
    )
    defaults.update(kwargs)
    return Checklist(**defaults)


def _item(item_id=None, *, checklist_id=None, order=0) -> ChecklistItem:
    return ChecklistItem(
        id=item_id or uuid.uuid4(),
        checklist_id=checklist_id or uuid.uuid4(),
        description="Book venue",
        status=ChecklistItemStatus.PENDING,
        due_date=date(2026, 4, 1),
        assigned_to="Planner",
        order=order,
    )


@pytest.fixture
def repos():
    return {
        "event": Mock(name="event_repo"),
        "checklist": Mock(name="checklist_repo"),
        "item": Mock(name="checklist_item_repo"),
        "dispatcher": Mock(name="event_dispatcher"),
        "collaborator": Mock(name="collaborator_repo"),
    }


@pytest.fixture
def handlers(repos):
    repos["collaborator"].get_by_event_and_user.return_value = None
    return ChecklistCommandHandlers(
        repos["checklist"], repos["item"], repos["dispatcher"],
        event_repo=repos["event"], collaborator_repo=repos["collaborator"],
    )


def _echo_saved(repo):
    repo.save.side_effect = lambda entity: entity


# ══════════════════════════════════════════════════════════════════════
# CREATE CHECKLIST
# ══════════════════════════════════════════════════════════════════════


class TestCreateChecklist:
    def test_create_with_category_resolution(self, handlers, repos):
        _echo_saved(repos["checklist"])
        event_id = uuid.uuid4()
        planner_id = uuid.uuid4()
        repos["event"].get_by_id.return_value = _event(event_id, planner_id)

        result = handlers.create_checklist(
            CreateChecklistCommand(
                event_id=event_id, actor_id=planner_id,
                name="Book wedding venue", due_date=date(2030, 6, 1),
            )
        )

        saved = repos["checklist"].save.call_args.args[0]
        assert saved.category == ChecklistCategory.VENUE
        assert result.category == "venue"

    def test_create_with_explicit_category(self, handlers, repos):
        _echo_saved(repos["checklist"])
        event_id = uuid.uuid4()
        planner_id = uuid.uuid4()
        repos["event"].get_by_id.return_value = _event(event_id, planner_id)

        result = handlers.create_checklist(
            CreateChecklistCommand(
                event_id=event_id, actor_id=planner_id,
                name="Random task", due_date=date(2030, 6, 1),
                category="finance",
            )
        )

        saved = repos["checklist"].save.call_args.args[0]
        assert saved.category == ChecklistCategory.FINANCE

    def test_create_dispatches_created_and_category_determined(self, handlers, repos):
        _echo_saved(repos["checklist"])
        event_id = uuid.uuid4()
        planner_id = uuid.uuid4()
        repos["event"].get_by_id.return_value = _event(event_id, planner_id)

        handlers.create_checklist(
            CreateChecklistCommand(
                event_id=event_id, actor_id=planner_id,
                name="Setup", due_date=date(2030, 6, 1),
            )
        )

        assert repos["dispatcher"].dispatch.call_count == 2
        first = repos["dispatcher"].dispatch.call_args_list[0].args[0]
        assert isinstance(first, ChecklistCreated)
        second = repos["dispatcher"].dispatch.call_args_list[1].args[0]
        assert isinstance(second, ChecklistCategoryDetermined)

    def test_create_rejects_unauthorized(self, handlers, repos):
        event_id = uuid.uuid4()
        repos["event"].get_by_id.return_value = _event(event_id, uuid.uuid4())
        repos["collaborator"].get_by_event_and_user.return_value = None

        with pytest.raises(AuthorizationError):
            handlers.create_checklist(
                CreateChecklistCommand(
                    event_id=event_id, actor_id=uuid.uuid4(),
                    name="Hack", due_date=date(2030, 6, 1),
                )
            )


# ══════════════════════════════════════════════════════════════════════
# COMPLETE CHECKLIST
# ══════════════════════════════════════════════════════════════════════


class TestCompleteChecklist:
    def test_complete_pending_checklist(self, handlers, repos):
        checklist_id = uuid.uuid4()
        event_id = uuid.uuid4()
        planner_id = uuid.uuid4()
        repos["event"].get_by_id.return_value = _event(event_id, planner_id)
        repos["checklist"].get_by_id.return_value = _checklist(checklist_id, event_id)
        _echo_saved(repos["checklist"])

        result = handlers.complete_checklist(
            CompleteChecklistCommand(
                checklist_id=checklist_id, event_id=event_id, actor_id=planner_id,
            )
        )

        saved = repos["checklist"].save.call_args.args[0]
        assert saved.status == ChecklistStatus.COMPLETED
        assert saved.completed_by == planner_id
        assert result.status == "completed"

    def test_complete_dispatches_checklist_completed(self, handlers, repos):
        checklist_id = uuid.uuid4()
        event_id = uuid.uuid4()
        planner_id = uuid.uuid4()
        repos["event"].get_by_id.return_value = _event(event_id, planner_id)
        repos["checklist"].get_by_id.return_value = _checklist(checklist_id, event_id)
        _echo_saved(repos["checklist"])

        handlers.complete_checklist(
            CompleteChecklistCommand(
                checklist_id=checklist_id, event_id=event_id, actor_id=planner_id,
            )
        )

        dispatched = repos["dispatcher"].dispatch.call_args.args[0]
        assert isinstance(dispatched, ChecklistCompleted)
        assert dispatched.completed_by == planner_id

    def test_complete_already_completed_raises(self, handlers, repos):
        checklist_id = uuid.uuid4()
        event_id = uuid.uuid4()
        planner_id = uuid.uuid4()
        repos["event"].get_by_id.return_value = _event(event_id, planner_id)
        repos["checklist"].get_by_id.return_value = _checklist(
            checklist_id, event_id, status=ChecklistStatus.COMPLETED,
        )

        with pytest.raises(ChecklistCompletedError):
            handlers.complete_checklist(
                CompleteChecklistCommand(
                    checklist_id=checklist_id, event_id=event_id, actor_id=planner_id,
                )
            )

        repos["dispatcher"].dispatch.assert_not_called()

    def test_complete_cross_event_raises(self, handlers, repos):
        checklist_id = uuid.uuid4()
        repos["event"].get_by_id.return_value = _event(uuid.uuid4(), uuid.uuid4())
        repos["checklist"].get_by_id.return_value = _checklist(
            checklist_id, event_id=uuid.uuid4(),
        )

        with pytest.raises(AuthorizationError):
            handlers.complete_checklist(
                CompleteChecklistCommand(
                    checklist_id=checklist_id, event_id=uuid.uuid4(), actor_id=uuid.uuid4(),
                )
            )


# ══════════════════════════════════════════════════════════════════════
# UPDATE CHECKLIST
# ══════════════════════════════════════════════════════════════════════


class TestUpdateChecklist:
    def test_update_dispatches_checklist_updated(self, handlers, repos):
        checklist_id = uuid.uuid4()
        event_id = uuid.uuid4()
        planner_id = uuid.uuid4()
        repos["event"].get_by_id.return_value = _event(event_id, planner_id)
        repos["checklist"].get_by_id.return_value = _checklist(checklist_id, event_id)
        _echo_saved(repos["checklist"])

        handlers.update_checklist(
            UpdateChecklistCommand(
                checklist_id=checklist_id, event_id=event_id, actor_id=planner_id,
                name="New Name",
            )
        )

        dispatched = repos["dispatcher"].dispatch.call_args.args[0]
        assert isinstance(dispatched, ChecklistUpdated)

    def test_update_rejects_completed(self, handlers, repos):
        checklist_id = uuid.uuid4()
        event_id = uuid.uuid4()
        planner_id = uuid.uuid4()
        repos["event"].get_by_id.return_value = _event(event_id, planner_id)
        repos["checklist"].get_by_id.return_value = _checklist(
            checklist_id, event_id, status=ChecklistStatus.COMPLETED,
        )

        with pytest.raises(ChecklistCompletedError):
            handlers.update_checklist(
                UpdateChecklistCommand(
                    checklist_id=checklist_id, event_id=event_id, actor_id=planner_id,
                    name="Hijack",
                )
            )


# ══════════════════════════════════════════════════════════════════════
# DELETE CHECKLIST (SOFT DELETE)
# ══════════════════════════════════════════════════════════════════════


class TestDeleteChecklist:
    def test_soft_delete_pending(self, handlers, repos):
        checklist_id = uuid.uuid4()
        event_id = uuid.uuid4()
        planner_id = uuid.uuid4()
        repos["event"].get_by_id.return_value = _event(event_id, planner_id)
        repos["checklist"].get_by_id.return_value = _checklist(checklist_id, event_id)
        _echo_saved(repos["checklist"])

        handlers.delete_checklist(
            DeleteChecklistCommand(
                checklist_id=checklist_id, event_id=event_id, actor_id=planner_id,
            )
        )

        saved = repos["checklist"].save.call_args.args[0]
        assert saved.is_deleted is True

    def test_soft_delete_dispatches_checklist_deleted(self, handlers, repos):
        checklist_id = uuid.uuid4()
        event_id = uuid.uuid4()
        planner_id = uuid.uuid4()
        repos["event"].get_by_id.return_value = _event(event_id, planner_id)
        repos["checklist"].get_by_id.return_value = _checklist(checklist_id, event_id)
        _echo_saved(repos["checklist"])

        handlers.delete_checklist(
            DeleteChecklistCommand(
                checklist_id=checklist_id, event_id=event_id, actor_id=planner_id,
            )
        )

        dispatched = repos["dispatcher"].dispatch.call_args.args[0]
        assert isinstance(dispatched, ChecklistDeleted)

    def test_delete_completed_raises(self, handlers, repos):
        checklist_id = uuid.uuid4()
        event_id = uuid.uuid4()
        planner_id = uuid.uuid4()
        repos["event"].get_by_id.return_value = _event(event_id, planner_id)
        repos["checklist"].get_by_id.return_value = _checklist(
            checklist_id, event_id, status=ChecklistStatus.COMPLETED,
        )

        with pytest.raises(ChecklistNotDeletable):
            handlers.delete_checklist(
                DeleteChecklistCommand(
                    checklist_id=checklist_id, event_id=event_id, actor_id=planner_id,
                )
            )

        repos["dispatcher"].dispatch.assert_not_called()


# ══════════════════════════════════════════════════════════════════════
# MARK OVERDUE (BACKGROUND WORKER)
# ══════════════════════════════════════════════════════════════════════


class TestMarkChecklistOverdue:
    def test_marks_pending_as_overdue(self, handlers, repos):
        checklist_id = uuid.uuid4()
        repos["checklist"].get_by_id.return_value = _checklist(checklist_id)
        _echo_saved(repos["checklist"])

        result = handlers.mark_checklist_overdue(checklist_id)

        saved = repos["checklist"].save.call_args.args[0]
        assert saved.status == ChecklistStatus.OVERDUE
        dispatched = repos["dispatcher"].dispatch.call_args.args[0]
        assert isinstance(dispatched, ChecklistMarkedOverdue)

    def test_idempotent_on_already_overdue(self, handlers, repos):
        checklist_id = uuid.uuid4()
        repos["checklist"].get_by_id.return_value = _checklist(
            checklist_id, status=ChecklistStatus.OVERDUE,
        )

        result = handlers.mark_checklist_overdue(checklist_id)

        assert result is None
        repos["checklist"].save.assert_not_called()

    def test_skips_completed(self, handlers, repos):
        checklist_id = uuid.uuid4()
        repos["checklist"].get_by_id.return_value = _checklist(
            checklist_id, status=ChecklistStatus.COMPLETED,
        )

        result = handlers.mark_checklist_overdue(checklist_id)

        assert result is None
        repos["checklist"].save.assert_not_called()

    def test_skips_deleted(self, handlers, repos):
        checklist_id = uuid.uuid4()
        repos["checklist"].get_by_id.return_value = _checklist(
            checklist_id, is_deleted=True,
        )

        result = handlers.mark_checklist_overdue(checklist_id)

        assert result is None
        repos["checklist"].save.assert_not_called()


# ══════════════════════════════════════════════════════════════════════
# DTO-ONLY RETURN VALUES
# ══════════════════════════════════════════════════════════════════════


class TestDTOReturnValues:
    def test_create_returns_dto(self, handlers, repos):
        _echo_saved(repos["checklist"])
        planner_id = uuid.uuid4()
        event_id = uuid.uuid4()
        repos["event"].get_by_id.return_value = _event(event_id, planner_id)

        result = handlers.create_checklist(
            CreateChecklistCommand(
                event_id=event_id, actor_id=planner_id,
                name="Test", due_date=date(2030, 6, 1),
            )
        )
        assert isinstance(result, ChecklistDTO)

    def test_complete_returns_dto(self, handlers, repos):
        event_id = uuid.uuid4()
        planner_id = uuid.uuid4()
        repos["event"].get_by_id.return_value = _event(event_id, planner_id)
        repos["checklist"].get_by_id.return_value = _checklist(event_id=event_id)
        _echo_saved(repos["checklist"])

        result = handlers.complete_checklist(
            CompleteChecklistCommand(
                checklist_id=uuid.uuid4(), event_id=event_id, actor_id=planner_id,
            )
        )
        assert isinstance(result, ChecklistDTO)
