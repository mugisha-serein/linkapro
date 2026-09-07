"""Workspace transaction consistency tests.

Verifies that workspace mutations maintain transactional consistency
between business state, Domain Events, and Outbox records.

Tests:
- Generic CRUD status updates produce correct events
- Dedicated status transitions produce correct events
- Metadata-only updates do not produce events
- Events are dispatched after persistence (not before)
- Failed mutations do not produce events
- Version checks prevent stale mutations
- Authorization prevents unauthorized mutations
- Cross-event mutations are rejected
"""

from __future__ import annotations

import uuid
from datetime import date
from unittest.mock import MagicMock, patch

import pytest
from django.test import TestCase, TransactionTestCase

from application.events.workspace.command_handlers.generic_crud import (
    _apply_task_update,
    _apply_budget_item_update,
    _apply_vendor_requirement_update,
    _apply_question_answer_update,
    _apply_timeline_item_update,
    _apply_document_update,
    update_workspace_item,
)
from application.events.workspace.commands import (
    TransitionTaskStatusCommand,
    TransitionBudgetItemStatusCommand,
    TransitionVendorRequirementStatusCommand,
    UpdateWorkspaceItemCommand,
)
from application.events.workspace.command_handlers.task_handlers import (
    transition_task_status,
)
from application.events.workspace.command_handlers.budget_handlers import (
    transition_budget_item_status,
)
from application.events.workspace.command_handlers.vendor_requirement_handlers import (
    transition_vendor_requirement_status,
)
from domain.events.shared.money import Money
from domain.events.workspace.entity import (
    EventBudgetItem,
    EventTask,
    EventVendorRequirement,
)
from domain.events.workspace.events import (
    TaskStatusChanged,
    TaskAssigned,
    BudgetItemStatusChanged,
    VendorRequirementStatusChanged,
)
from domain.events.workspace.errors import (
    ConcurrencyConflict,
    InvalidStatusTransition,
    WorkspaceError,
)
from domain.events.workspace.value_objects import (
    BudgetItemStatus,
    TaskStatus,
    VendorRequirementStatus,
)


# ── Helpers ───────────────────────────────────────────────────────────

def _make_task(**overrides):
    defaults = {
        "id": uuid.uuid4(),
        "event_id": uuid.uuid4(),
        "stage_id": uuid.uuid4(),
        "title": "Book venue",
        "description": "Find a venue",
        "status": TaskStatus.PENDING,
        "due_date": date(2027, 8, 1),
        "assigned_to": None,
        "notes": "",
        "order": 0,
        "version": 1,
    }
    defaults.update(overrides)
    return EventTask(**defaults)


def _make_budget_item(**overrides):
    defaults = {
        "id": uuid.uuid4(),
        "event_id": uuid.uuid4(),
        "stage_id": uuid.uuid4(),
        "category": "catering",
        "item": "Wedding cake",
        "estimated_cost": Money("150000"),
        "actual_cost": None,
        "status": BudgetItemStatus.PLANNED,
        "notes": "",
        "order": 0,
        "version": 1,
    }
    defaults.update(overrides)
    return EventBudgetItem(**defaults)


def _make_vendor_requirement(**overrides):
    defaults = {
        "id": uuid.uuid4(),
        "event_id": uuid.uuid4(),
        "stage_id": uuid.uuid4(),
        "category": "photography",
        "title": "Find a photographer",
        "description": "Professional wedding photographer",
        "minimum_budget": Money("50000"),
        "maximum_budget": Money("200000"),
        "status": VendorRequirementStatus.OPEN,
        "notes": "",
        "order": 0,
        "version": 1,
    }
    defaults.update(overrides)
    return EventVendorRequirement(**defaults)


def _make_handler(**overrides):
    """Create a mock WorkspaceCommandHandlers with required repos."""
    handler = MagicMock()
    handler.stage_repo = MagicMock()
    handler.task_repo = MagicMock()
    handler.budget_item_repo = MagicMock()
    handler.vendor_req_repo = MagicMock()
    handler.qa_repo = MagicMock()
    handler.timeline_item_repo = MagicMock()
    handler.document_repo = MagicMock()
    handler.event_repo = MagicMock()
    handler.event_dispatcher = MagicMock()
    handler._require_owner = MagicMock()
    handler._check_version = MagicMock()
    for k, v in overrides.items():
        setattr(handler, k, v)
    return handler


# ══════════════════════════════════════════════════════════════════════
# 1. GENERIC CRUD — EVENT DISPATCH AFTER PERSISTENCE
# ══════════════════════════════════════════════════════════════════════

class TestGenericCrudEventDispatch:
    """Verify update_workspace_item dispatches events AFTER persistence."""

    def test_task_status_change_dispatches_event_after_save(self):
        """Task status change must dispatch event after repository save."""
        handler = _make_handler()
        event_id = uuid.uuid4()
        entity = _make_task(event_id=event_id, status=TaskStatus.PENDING)
        handler.task_repo.get_by_id.return_value = entity
        handler.task_repo.save.return_value = entity

        cmd = UpdateWorkspaceItemCommand(
            event_id=event_id,
            actor_id=uuid.uuid4(),
            item_id=entity.id,
            model_name="eventtask",
            data={"status": "in_progress"},
            expected_version=None,
        )

        # Track call order using a list.
        call_order = []

        def tracking_save(e):
            call_order.append("save")
            return e

        def tracking_dispatch(event):
            call_order.append("dispatch")

        handler.task_repo.save.side_effect = tracking_save
        handler.event_dispatcher.dispatch.side_effect = tracking_dispatch

        update_workspace_item(handler, cmd)

        # Save must happen before dispatch.
        assert call_order == ["save", "dispatch"]

    def test_budget_status_change_dispatches_event_after_save(self):
        """Budget status change must dispatch event after repository save."""
        handler = _make_handler()
        event_id = uuid.uuid4()
        entity = _make_budget_item(
            event_id=event_id, status=BudgetItemStatus.PLANNED
        )
        handler.budget_item_repo.get_by_id.return_value = entity
        handler.budget_item_repo.save.return_value = entity

        cmd = UpdateWorkspaceItemCommand(
            event_id=event_id,
            actor_id=uuid.uuid4(),
            item_id=entity.id,
            model_name="eventbudgetitem",
            data={"status": "quoted"},
            expected_version=None,
        )

        call_order = []

        def tracking_save(e):
            call_order.append("save")
            return e

        def tracking_dispatch(event):
            call_order.append("dispatch")

        handler.budget_item_repo.save.side_effect = tracking_save
        handler.event_dispatcher.dispatch.side_effect = tracking_dispatch

        update_workspace_item(handler, cmd)

        assert call_order == ["save", "dispatch"]

    def test_metadata_only_no_event_dispatch(self):
        """Metadata-only update should not dispatch any events."""
        handler = _make_handler()
        event_id = uuid.uuid4()
        entity = _make_task(event_id=event_id)
        handler.task_repo.get_by_id.return_value = entity
        handler.task_repo.save.return_value = entity

        cmd = UpdateWorkspaceItemCommand(
            event_id=event_id,
            actor_id=uuid.uuid4(),
            item_id=entity.id,
            model_name="eventtask",
            data={"title": "New title"},
            expected_version=None,
        )

        update_workspace_item(handler, cmd)

        handler.event_dispatcher.dispatch.assert_not_called()


# ══════════════════════════════════════════════════════════════════════
# 2. DEDICATED HANDLERS — EVENT DISPATCH VERIFICATION
# ══════════════════════════════════════════════════════════════════════

class TestDedicatedHandlerEventDispatch:
    """Verify dedicated transition handlers dispatch events correctly."""

    def test_task_transition_dispatches_event(self):
        """transition_task_status must dispatch TaskStatusChanged."""
        handler = _make_handler()
        event_id = uuid.uuid4()
        entity = _make_task(event_id=event_id, status=TaskStatus.PENDING)
        handler.task_repo.get_by_id.return_value = entity
        handler.task_repo.save.return_value = entity

        cmd = TransitionTaskStatusCommand(
            event_id=event_id,
            actor_id=uuid.uuid4(),
            task_id=entity.id,
            target_status="in_progress",
            expected_version=1,
        )

        transition_task_status(handler, cmd)

        handler.event_dispatcher.dispatch.assert_called_once()
        event = handler.event_dispatcher.dispatch.call_args[0][0]
        assert isinstance(event, TaskStatusChanged)
        assert event.old_status == "pending"
        assert event.new_status == "in_progress"

    def test_budget_transition_dispatches_event(self):
        """transition_budget_item_status must dispatch BudgetItemStatusChanged."""
        handler = _make_handler()
        event_id = uuid.uuid4()
        entity = _make_budget_item(
            event_id=event_id, status=BudgetItemStatus.PLANNED
        )
        handler.budget_item_repo.get_by_id.return_value = entity
        handler.budget_item_repo.save.return_value = entity

        cmd = TransitionBudgetItemStatusCommand(
            event_id=event_id,
            actor_id=uuid.uuid4(),
            item_id=entity.id,
            target_status="quoted",
            expected_version=1,
        )

        transition_budget_item_status(handler, cmd)

        handler.event_dispatcher.dispatch.assert_called_once()
        event = handler.event_dispatcher.dispatch.call_args[0][0]
        assert isinstance(event, BudgetItemStatusChanged)

    def test_vendor_req_transition_dispatches_event(self):
        """transition_vendor_requirement_status must dispatch VendorRequirementStatusChanged."""
        handler = _make_handler()
        event_id = uuid.uuid4()
        entity = _make_vendor_requirement(
            event_id=event_id, status=VendorRequirementStatus.OPEN
        )
        handler.vendor_req_repo.get_by_id.return_value = entity
        handler.vendor_req_repo.save.return_value = entity

        cmd = TransitionVendorRequirementStatusCommand(
            event_id=event_id,
            actor_id=uuid.uuid4(),
            requirement_id=entity.id,
            target_status="shortlisted",
            expected_version=1,
        )

        transition_vendor_requirement_status(handler, cmd)

        handler.event_dispatcher.dispatch.assert_called_once()
        event = handler.event_dispatcher.dispatch.call_args[0][0]
        assert isinstance(event, VendorRequirementStatusChanged)


# ══════════════════════════════════════════════════════════════════════
# 3. GENERIC vs DEDICATED — CONSISTENT BUSINESS SEMANTICS
# ══════════════════════════════════════════════════════════════════════

class TestGenericVsDedicatedConsistency:
    """Verify generic and dedicated paths produce consistent results."""

    def test_task_status_same_event_type(self):
        """Both paths must produce TaskStatusChanged for status changes."""
        # Generic path
        entity_generic = _make_task(status=TaskStatus.PENDING)
        events_generic = _apply_task_update(entity_generic, {"status": "in_progress"})

        # Dedicated path
        entity_dedicated = _make_task(status=TaskStatus.PENDING)
        entity_dedicated.transition_status(TaskStatus("in_progress"))

        # Same final state.
        assert entity_generic.status == entity_dedicated.status
        assert entity_generic.status == TaskStatus.IN_PROGRESS

        # Same event type.
        assert len(events_generic) == 1
        assert isinstance(events_generic[0], TaskStatusChanged)
        assert events_generic[0].old_status == "pending"
        assert events_generic[0].new_status == "in_progress"

    def test_budget_status_same_event_type(self):
        """Both paths must produce BudgetItemStatusChanged for status changes."""
        entity_generic = _make_budget_item(status=BudgetItemStatus.PLANNED)
        events_generic = _apply_budget_item_update(entity_generic, {"status": "quoted"})

        entity_dedicated = _make_budget_item(status=BudgetItemStatus.PLANNED)
        entity_dedicated.transition_status(BudgetItemStatus("quoted"))

        assert entity_generic.status == entity_dedicated.status
        assert len(events_generic) == 1
        assert isinstance(events_generic[0], BudgetItemStatusChanged)

    def test_vendor_req_status_same_event_type(self):
        """Both paths must produce VendorRequirementStatusChanged for status changes."""
        entity_generic = _make_vendor_requirement(status=VendorRequirementStatus.OPEN)
        events_generic = _apply_vendor_requirement_update(
            entity_generic, {"status": "shortlisted"}
        )

        entity_dedicated = _make_vendor_requirement(status=VendorRequirementStatus.OPEN)
        entity_dedicated.transition_status(VendorRequirementStatus("shortlisted"))

        assert entity_generic.status == entity_dedicated.status
        assert len(events_generic) == 1
        assert isinstance(events_generic[0], VendorRequirementStatusChanged)


# ══════════════════════════════════════════════════════════════════════
# 4. FAILURE SCENARIOS — NO EVENTS ON FAILURE
# ══════════════════════════════════════════════════════════════════════

class TestFailureScenarios:
    """Verify no events are produced when mutations fail."""

    def test_save_failure_no_event_dispatch(self):
        """If repository save fails, no events should be dispatched."""
        handler = _make_handler()
        event_id = uuid.uuid4()
        entity = _make_task(event_id=event_id, status=TaskStatus.PENDING)
        handler.task_repo.get_by_id.return_value = entity
        handler.task_repo.save.side_effect = Exception("Database error")

        cmd = UpdateWorkspaceItemCommand(
            event_id=event_id,
            actor_id=uuid.uuid4(),
            item_id=entity.id,
            model_name="eventtask",
            data={"status": "in_progress"},
            expected_version=None,
        )

        with pytest.raises(Exception, match="Database error"):
            update_workspace_item(handler, cmd)

        handler.event_dispatcher.dispatch.assert_not_called()

    def test_version_check_failure_no_event_dispatch(self):
        """If version check fails, no events should be dispatched."""
        handler = _make_handler()
        event_id = uuid.uuid4()
        entity = _make_task(event_id=event_id, status=TaskStatus.PENDING, version=3)
        handler.task_repo.get_by_id.return_value = entity
        handler._check_version.side_effect = ConcurrencyConflict("Stale")

        cmd = UpdateWorkspaceItemCommand(
            event_id=event_id,
            actor_id=uuid.uuid4(),
            item_id=entity.id,
            model_name="eventtask",
            data={"status": "in_progress"},
            expected_version=1,  # Stale
        )

        with pytest.raises(ConcurrencyConflict):
            update_workspace_item(handler, cmd)

        handler.event_dispatcher.dispatch.assert_not_called()

    def test_authorization_failure_no_event_dispatch(self):
        """If authorization fails, no events should be dispatched."""
        handler = _make_handler()
        handler._require_owner.side_effect = WorkspaceError("Not owner")

        cmd = UpdateWorkspaceItemCommand(
            event_id=uuid.uuid4(),
            actor_id=uuid.uuid4(),
            item_id=uuid.uuid4(),
            model_name="eventtask",
            data={"status": "in_progress"},
            expected_version=None,
        )

        with pytest.raises(WorkspaceError, match="Not owner"):
            update_workspace_item(handler, cmd)

        handler.event_dispatcher.dispatch.assert_not_called()

    def test_cross_event_failure_no_event_dispatch(self):
        """If cross-event check fails, no events should be dispatched."""
        handler = _make_handler()
        event_a = uuid.uuid4()
        event_b = uuid.uuid4()
        entity = _make_task(event_id=event_a)
        handler.task_repo.get_by_id.return_value = entity

        cmd = UpdateWorkspaceItemCommand(
            event_id=event_b,  # Wrong event
            actor_id=uuid.uuid4(),
            item_id=entity.id,
            model_name="eventtask",
            data={"status": "in_progress"},
            expected_version=None,
        )

        with pytest.raises(ValueError, match="not found"):
            update_workspace_item(handler, cmd)

        handler.event_dispatcher.dispatch.assert_not_called()

    def test_invalid_status_transition_no_event_dispatch(self):
        """If status transition is invalid, no events should be dispatched."""
        handler = _make_handler()
        event_id = uuid.uuid4()
        entity = _make_task(event_id=event_id, status=TaskStatus.COMPLETED)
        handler.task_repo.get_by_id.return_value = entity

        cmd = UpdateWorkspaceItemCommand(
            event_id=event_id,
            actor_id=uuid.uuid4(),
            item_id=entity.id,
            model_name="eventtask",
            data={"status": "pending"},  # Invalid: COMPLETED -> PENDING
            expected_version=None,
        )

        with pytest.raises(InvalidStatusTransition):
            update_workspace_item(handler, cmd)

        handler.event_dispatcher.dispatch.assert_not_called()


# ══════════════════════════════════════════════════════════════════════
# 5. DOMAIN EVENT PAYLOAD INTEGRITY
# ══════════════════════════════════════════════════════════════════════

class TestDomainEventPayloadIntegrity:
    """Verify Domain Event payloads contain correct data."""

    def test_task_status_event_payload(self):
        """TaskStatusChanged must contain correct event_id, task_id, statuses."""
        entity = _make_task(status=TaskStatus.PENDING)
        events = _apply_task_update(entity, {"status": "in_progress"})

        assert len(events) == 1
        event = events[0]
        assert isinstance(event, TaskStatusChanged)
        assert event.event_id == entity.event_id
        assert event.task_id == entity.id
        assert event.old_status == "pending"
        assert event.new_status == "in_progress"
        assert event.changed_by is None  # Generic CRUD doesn't set actor

    def test_task_assignment_event_payload(self):
        """TaskAssigned must contain correct event_id, task_id, assigned_to."""
        entity = _make_task(assigned_to=None)
        assignee = uuid.uuid4()
        events = _apply_task_update(entity, {"assigned_to": assignee})

        assert len(events) == 1
        event = events[0]
        assert isinstance(event, TaskAssigned)
        assert event.event_id == entity.event_id
        assert event.task_id == entity.id
        assert event.assigned_to == assignee

    def test_budget_status_event_payload(self):
        """BudgetItemStatusChanged must contain correct data."""
        entity = _make_budget_item(status=BudgetItemStatus.PLANNED)
        events = _apply_budget_item_update(entity, {"status": "quoted"})

        assert len(events) == 1
        event = events[0]
        assert isinstance(event, BudgetItemStatusChanged)
        assert event.event_id == entity.event_id
        assert event.item_id == entity.id
        assert event.old_status == "planned"
        assert event.new_status == "quoted"

    def test_vendor_req_status_event_payload(self):
        """VendorRequirementStatusChanged must contain correct data."""
        entity = _make_vendor_requirement(status=VendorRequirementStatus.OPEN)
        events = _apply_vendor_requirement_update(entity, {"status": "shortlisted"})

        assert len(events) == 1
        event = events[0]
        assert isinstance(event, VendorRequirementStatusChanged)
        assert event.event_id == entity.event_id
        assert event.requirement_id == entity.id
        assert event.old_status == "open"
        assert event.new_status == "shortlisted"


# ══════════════════════════════════════════════════════════════════════
# 6. VERSION INCREMENT CONSISTENCY
# ══════════════════════════════════════════════════════════════════════

class TestVersionIncrementConsistency:
    """Verify version increments are consistent across paths."""

    def test_status_change_increments_version_once(self):
        """Status change should increment version exactly once via Domain method."""
        entity = _make_task(status=TaskStatus.PENDING, version=1)
        _apply_task_update(entity, {"status": "in_progress"})
        # transition_status increments version once.
        assert entity.version == 2

    def test_metadata_change_increments_version_once(self):
        """Metadata change should increment version exactly once."""
        entity = _make_task(version=1)
        _apply_task_update(entity, {"title": "New title"})
        assert entity.version == 2

    def test_empty_data_increments_version_once(self):
        """Empty data should increment version exactly once."""
        entity = _make_task(version=5)
        _apply_task_update(entity, {})
        assert entity.version == 6

    def test_combined_change_increments_version_twice(self):
        """Combined status + metadata should increment version twice."""
        entity = _make_task(status=TaskStatus.PENDING, version=1)
        _apply_task_update(entity, {"status": "in_progress", "title": "New"})
        # transition_status (+1) + update_metadata (+1) = 2
        assert entity.version == 3
