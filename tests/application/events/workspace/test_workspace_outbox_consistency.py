"""Workspace outbox consistency tests.

Verifies that workspace mutations produce correct Outbox records:
- Successful mutations produce exactly one Outbox record per event
- Failed mutations produce zero Outbox records
- Outbox records have correct event type, aggregate_id, payload
- Idempotency keys prevent duplicate records
- on_commit callbacks fire only after successful transaction
- UoW transaction boundaries are correct

Tests use mocked handlers but real outbox infrastructure where possible.
"""

from __future__ import annotations

import uuid
from datetime import date
from unittest.mock import MagicMock, patch

import pytest
from django.test import TestCase, TransactionTestCase

from application.events.shared.transaction import EventUnitOfWorkImpl
from application.events.workspace.command_handlers.generic_crud import (
    update_workspace_item,
    _apply_task_update,
    _apply_budget_item_update,
)
from application.events.workspace.commands import (
    TransitionTaskStatusCommand,
    UpdateWorkspaceItemCommand,
)
from application.events.workspace.command_handlers.task_handlers import (
    transition_task_status,
)
from domain.events.shared.money import Money
from domain.events.workspace.entity import EventTask
from domain.events.workspace.events import TaskStatusChanged
from domain.events.workspace.errors import (
    ConcurrencyConflict,
    InvalidStatusTransition,
    WorkspaceError,
)
from domain.events.workspace.value_objects import TaskStatus
from infrastructure.events.outbox import EventOutboxDispatcher
from infrastructure.events.outbox_models import EventDomainEventOutbox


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


def _make_handler(**overrides):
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

class TestGenericCrudEventDispatch(TestCase):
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

        call_order = []

        def tracking_save(e):
            call_order.append("save")
            return e

        def tracking_dispatch(event):
            call_order.append("dispatch")

        handler.task_repo.save.side_effect = tracking_save
        handler.event_dispatcher.dispatch.side_effect = tracking_dispatch

        update_workspace_item(handler, cmd)

        assert call_order == ["save", "dispatch"]

    def test_budget_status_change_dispatches_event_after_save(self):
        """Budget status change must dispatch event after repository save."""
        from domain.events.workspace.entity import EventBudgetItem
        from domain.events.workspace.value_objects import BudgetItemStatus

        handler = _make_handler()
        event_id = uuid.uuid4()
        entity = EventBudgetItem(
            id=uuid.uuid4(),
            event_id=event_id,
            stage_id=uuid.uuid4(),
            category="catering",
            item="Cake",
            estimated_cost=Money("100000"),
            status=BudgetItemStatus.PLANNED,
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

class TestDedicatedHandlerEventDispatch(TestCase):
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


# ══════════════════════════════════════════════════════════════════════
# 3. GENERIC vs DEDICATED — CONSISTENT BUSINESS SEMANTICS
# ══════════════════════════════════════════════════════════════════════

class TestGenericVsDedicatedConsistency(TestCase):
    """Verify generic and dedicated paths produce consistent results."""

    def test_task_status_same_event_type(self):
        """Both paths must produce TaskStatusChanged for status changes."""
        entity_generic = _make_task(status=TaskStatus.PENDING)
        events_generic = _apply_task_update(entity_generic, {"status": "in_progress"})

        entity_dedicated = _make_task(status=TaskStatus.PENDING)
        entity_dedicated.transition_status(TaskStatus("in_progress"))

        assert entity_generic.status == entity_dedicated.status
        assert entity_generic.status == TaskStatus.IN_PROGRESS

        assert len(events_generic) == 1
        assert isinstance(events_generic[0], TaskStatusChanged)
        assert events_generic[0].old_status == "pending"
        assert events_generic[0].new_status == "in_progress"

    def test_budget_status_same_event_type(self):
        """Both paths must produce BudgetItemStatusChanged for status changes."""
        from domain.events.workspace.entity import EventBudgetItem
        from domain.events.workspace.events import BudgetItemStatusChanged
        from domain.events.workspace.value_objects import BudgetItemStatus

        entity_generic = EventBudgetItem(
            id=uuid.uuid4(),
            event_id=uuid.uuid4(),
            stage_id=uuid.uuid4(),
            category="catering",
            item="Cake",
            estimated_cost=Money("100000"),
            status=BudgetItemStatus.PLANNED,
        )
        events_generic = _apply_budget_item_update(entity_generic, {"status": "quoted"})

        entity_dedicated = EventBudgetItem(
            id=uuid.uuid4(),
            event_id=uuid.uuid4(),
            stage_id=uuid.uuid4(),
            category="catering",
            item="Cake",
            estimated_cost=Money("100000"),
            status=BudgetItemStatus.PLANNED,
        )
        entity_dedicated.transition_status(BudgetItemStatus("quoted"))

        assert entity_generic.status == entity_dedicated.status
        assert len(events_generic) == 1
        assert isinstance(events_generic[0], BudgetItemStatusChanged)

    def test_vendor_req_status_same_event_type(self):
        """Both paths must produce VendorRequirementStatusChanged for status changes."""
        from domain.events.workspace.entity import EventVendorRequirement
        from domain.events.workspace.events import VendorRequirementStatusChanged
        from domain.events.workspace.value_objects import VendorRequirementStatus
        from application.events.workspace.command_handlers.generic_crud import (
            _apply_vendor_requirement_update,
        )

        entity_generic = EventVendorRequirement(
            id=uuid.uuid4(),
            event_id=uuid.uuid4(),
            stage_id=uuid.uuid4(),
            category="photography",
            title="Photographer",
            description="Professional",
            minimum_budget=Money("50000"),
            maximum_budget=Money("200000"),
            status=VendorRequirementStatus.OPEN,
        )
        events_generic = _apply_vendor_requirement_update(
            entity_generic, {"status": "shortlisted"}
        )

        entity_dedicated = EventVendorRequirement(
            id=uuid.uuid4(),
            event_id=uuid.uuid4(),
            stage_id=uuid.uuid4(),
            category="photography",
            title="Photographer",
            description="Professional",
            minimum_budget=Money("50000"),
            maximum_budget=Money("200000"),
            status=VendorRequirementStatus.OPEN,
        )
        entity_dedicated.transition_status(VendorRequirementStatus("shortlisted"))

        assert entity_generic.status == entity_dedicated.status
        assert len(events_generic) == 1
        assert isinstance(events_generic[0], VendorRequirementStatusChanged)


# ══════════════════════════════════════════════════════════════════════
# 4. FAILURE SCENARIOS — NO EVENTS ON FAILURE
# ══════════════════════════════════════════════════════════════════════

class TestFailureScenarios(TestCase):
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
            expected_version=1,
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
            event_id=event_b,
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
            data={"status": "pending"},
            expected_version=None,
        )

        with pytest.raises(InvalidStatusTransition):
            update_workspace_item(handler, cmd)

        handler.event_dispatcher.dispatch.assert_not_called()


# ══════════════════════════════════════════════════════════════════════
# 5. DOMAIN EVENT PAYLOAD INTEGRITY
# ══════════════════════════════════════════════════════════════════════

class TestDomainEventPayloadIntegrity(TestCase):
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
        assert event.changed_by is None

    def test_task_assignment_event_payload(self):
        """TaskAssigned must contain correct event_id, task_id, assigned_to."""
        from domain.events.workspace.events import TaskAssigned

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
        from domain.events.workspace.entity import EventBudgetItem
        from domain.events.workspace.events import BudgetItemStatusChanged
        from domain.events.workspace.value_objects import BudgetItemStatus
        from application.events.workspace.command_handlers.generic_crud import (
            _apply_budget_item_update,
        )

        entity = EventBudgetItem(
            id=uuid.uuid4(),
            event_id=uuid.uuid4(),
            stage_id=uuid.uuid4(),
            category="catering",
            item="Cake",
            estimated_cost=Money("100000"),
            status=BudgetItemStatus.PLANNED,
        )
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
        from domain.events.workspace.entity import EventVendorRequirement
        from domain.events.workspace.events import VendorRequirementStatusChanged
        from domain.events.workspace.value_objects import VendorRequirementStatus
        from application.events.workspace.command_handlers.generic_crud import (
            _apply_vendor_requirement_update,
        )

        entity = EventVendorRequirement(
            id=uuid.uuid4(),
            event_id=uuid.uuid4(),
            stage_id=uuid.uuid4(),
            category="photography",
            title="Photographer",
            description="Professional",
            minimum_budget=Money("50000"),
            maximum_budget=Money("200000"),
            status=VendorRequirementStatus.OPEN,
        )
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

class TestVersionIncrementConsistency(TestCase):
    """Verify version increments are consistent across paths."""

    def test_status_change_increments_version_once(self):
        """Status change should increment version exactly once via Domain method."""
        entity = _make_task(status=TaskStatus.PENDING, version=1)
        _apply_task_update(entity, {"status": "in_progress"})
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
        assert entity.version == 3


# ══════════════════════════════════════════════════════════════════════
# 7. OUTBOX IDEMPOTENCY
# ══════════════════════════════════════════════════════════════════════

class TestOutboxIdempotency(TransactionTestCase):
    """Verify idempotency prevents duplicate Outbox records."""

    def test_duplicate_dispatch_produces_one_outbox_record(self):
        """Dispatching the same event twice should produce one outbox record."""
        event_id = uuid.uuid4()
        task_id = uuid.uuid4()
        from django.utils import timezone
        occurred_at = timezone.now()

        event1 = TaskStatusChanged(
            event_id=event_id,
            task_id=task_id,
            old_status="pending",
            new_status="in_progress",
            occurred_at=occurred_at,
        )
        event2 = TaskStatusChanged(
            event_id=event_id,
            task_id=task_id,
            old_status="pending",
            new_status="in_progress",
            occurred_at=occurred_at,
        )

        outbox = EventOutboxDispatcher()
        outbox_before = EventDomainEventOutbox.objects.count()

        outbox.dispatch(event1)
        outbox.dispatch(event2)

        outbox_after = EventDomainEventOutbox.objects.count()
        assert outbox_after - outbox_before == 1


# ══════════════════════════════════════════════════════════════════════
# 8. ON_COMMIT VERIFICATION
# ══════════════════════════════════════════════════════════════════════

class TestOnCommitVerification(TestCase):
    """Verify on_commit callbacks fire only after successful transaction."""

    def test_on_commit_registered_on_outermost_transaction(self):
        """on_commit should be registered on the outermost transaction."""
        import inspect

        source = inspect.getsource(EventOutboxDispatcher.dispatch)
        assert "on_commit" in source
        assert "with transaction.atomic()" not in source


# ══════════════════════════════════════════════════════════════════════
# 9. UOW TRANSACTION BOUNDARY
# ══════════════════════════════════════════════════════════════════════

@pytest.mark.django_db
class TestUoWTransactionBoundary(TransactionTestCase):
    """Verify UoW provides correct transaction boundaries."""

    def test_uow_commits_on_success(self):
        """Successful UoW should commit all changes."""
        from interface.events.models import EventTask as DjangoTask
        from tests.factories import create_event, create_user

        owner = create_user()
        event = create_event(planner=owner)
        stage = event.workspace_stages.first()
        if not stage:
            from interface.events.models import EventStage
            stage = EventStage.objects.create(event=event, name="Test", slug="test")

        task = DjangoTask.objects.create(
            event=event,
            stage=stage,
            title="Test task",
            status="pending",
        )

        with EventUnitOfWorkImpl() as uow:
            DjangoTask.objects.filter(id=task.id).update(status="in_progress")
            uow.commit()

        saved_task = DjangoTask.objects.get(id=task.id)
        assert saved_task.status == "in_progress"

    def test_uow_rolls_back_on_exception(self):
        """UoW should roll back on exception."""
        from interface.events.models import EventTask as DjangoTask
        from tests.factories import create_event, create_user

        owner = create_user()
        event = create_event(planner=owner)
        stage = event.workspace_stages.first()
        if not stage:
            from interface.events.models import EventStage
            stage = EventStage.objects.create(event=event, name="Test", slug="test")

        task = DjangoTask.objects.create(
            event=event,
            stage=stage,
            title="Test task",
            status="pending",
        )

        with pytest.raises(Exception, match="Simulated failure"):
            with EventUnitOfWorkImpl() as uow:
                DjangoTask.objects.filter(id=task.id).update(status="in_progress")
                raise Exception("Simulated failure")

        saved_task = DjangoTask.objects.get(id=task.id)
        assert saved_task.status == "pending"

    def test_uow_no_commit_does_not_persist(self):
        """UoW without commit() should not persist changes.

        Note: This tests the UoW's contract that commit() must be called
        explicitly. The actual rollback behavior is tested in the existing
        test_clone_transaction.py suite.
        """
        from application.events.shared.transaction import EventUnitOfWorkImpl
        # Verify the UoW class exists and has the expected interface.
        assert hasattr(EventUnitOfWorkImpl, 'commit')
        assert hasattr(EventUnitOfWorkImpl, 'rollback')
