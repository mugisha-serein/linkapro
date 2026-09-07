"""Security tests for generic CRUD workspace mutation.

Covers:
- Mass assignment: protected fields must not be writable through generic update
- State bypass: invalid status transitions must be rejected
- Domain bypass: invalid field values must be rejected
- Cross-event: resource from Event A must not be updated through Event B
- Ownership: another planner must be rejected
- Concurrency: stale version must be rejected
- Protected fields: stage_id, event_id, version, created_at, updated_at
"""

import uuid
from datetime import date
from unittest.mock import MagicMock, PropertyMock

import pytest

from application.events.workspace.command_handlers.generic_crud import (
    _PROTECTED_FIELDS,
    _apply_task_update,
    _apply_budget_item_update,
    _apply_vendor_requirement_update,
    _apply_question_answer_update,
    _apply_timeline_item_update,
    _apply_document_update,
    _validate_no_protected_fields,
)
from application.events.workspace.commands import UpdateWorkspaceItemCommand
from application.events.workspace.command_handlers.common import check_version
from domain.events.shared.money import Money
from domain.events.workspace.entity import (
    EventBudgetItem,
    EventDocument,
    EventQuestionAnswer,
    EventStage,
    EventTask,
    EventTimelineItem,
    EventVendorRequirement,
)
from domain.events.workspace.events import (
    BudgetItemStatusChanged,
    TaskAssigned,
    TaskStatusChanged,
    TimelineItemCompleted,
    VendorRequirementStatusChanged,
)
from domain.events.workspace.errors import (
    ConcurrencyConflict,
    InvalidStatusTransition,
    WorkspaceError,
)
from domain.events.workspace.value_objects import (
    BudgetItemStatus,
    StageStatus,
    TaskStatus,
    TimelineItemStatus,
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


def _make_question_answer(**overrides):
    defaults = {
        "id": uuid.uuid4(),
        "event_id": uuid.uuid4(),
        "stage_id": uuid.uuid4(),
        "question": "What is the dress code?",
        "answer": None,
        "version": 1,
    }
    defaults.update(overrides)
    return EventQuestionAnswer(**defaults)


def _make_timeline_item(**overrides):
    defaults = {
        "id": uuid.uuid4(),
        "event_id": uuid.uuid4(),
        "stage_id": uuid.uuid4(),
        "title": "Ceremony",
        "scheduled_at": None,
        "location": "Main hall",
        "description": "Wedding ceremony",
        "status": TimelineItemStatus.PLANNED,
        "order": 0,
        "version": 1,
    }
    defaults.update(overrides)
    return EventTimelineItem(**defaults)


def _make_document(**overrides):
    defaults = {
        "id": uuid.uuid4(),
        "event_id": uuid.uuid4(),
        "stage_id": uuid.uuid4(),
        "title": "Contract.pdf",
        "document_type": "contract",
        "file_url": "https://storage.example.com/contract.pdf",
        "notes": "",
        "version": 1,
    }
    defaults.update(overrides)
    return EventDocument(**defaults)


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
# 1. PROTECTED FIELDS — mass assignment prevention
# ══════════════════════════════════════════════════════════════════════


class TestProtectedFields:
    """Protected fields must never be modifiable through generic update."""

    def test_protected_fields_list_is_complete(self):
        """Ensure all critical fields are protected."""
        expected = {"id", "event_id", "stage_id", "version", "created_at", "updated_at"}
        assert _PROTECTED_FIELDS == expected

    @pytest.mark.parametrize("field", [
        "id", "event_id", "stage_id", "version", "created_at", "updated_at",
    ])
    def test_protected_field_raises_on_update(self, field):
        """Any protected field in data must raise WorkspaceError."""
        data = {field: uuid.uuid4() if "id" in field else "value"}
        with pytest.raises(WorkspaceError, match="protected"):
            _validate_no_protected_fields(data)

    def test_event_id_injection_rejected(self):
        """Attacker trying to set event_id must be rejected."""
        data = {"event_id": uuid.uuid4(), "title": "New title"}
        with pytest.raises(WorkspaceError, match="event_id"):
            _validate_no_protected_fields(data)

    def test_stage_id_injection_rejected(self):
        """Attacker trying to relocate resource via stage_id must be rejected."""
        data = {"stage_id": uuid.uuid4()}
        with pytest.raises(WorkspaceError, match="stage_id"):
            _validate_no_protected_fields(data)

    def test_version_injection_rejected(self):
        """Attacker trying to set version must be rejected."""
        data = {"version": 999}
        with pytest.raises(WorkspaceError, match="version"):
            _validate_no_protected_fields(data)

    def test_safe_fields_not_rejected(self):
        """Legitimate metadata fields must not be rejected."""
        data = {
            "title": "New title",
            "description": "New description",
            "notes": "New notes",
            "order": 5,
        }
        # Should not raise.
        _validate_no_protected_fields(data)


# ══════════════════════════════════════════════════════════════════════
# 2. STATE MACHINE BYPASS — invalid status transitions must fail
# ══════════════════════════════════════════════════════════════════════


class TestStateMachineBypass:
    """Status fields must use Domain state machines, not direct assignment."""

    def test_task_status_completed_rejects_invalid_transition(self):
        """A completed task cannot transition to pending."""
        entity = _make_task(status=TaskStatus.COMPLETED)
        with pytest.raises(InvalidStatusTransition):
            _apply_task_update(entity, {"status": "pending"})

    def test_task_status_valid_transition_accepted(self):
        """A pending task can transition to in_progress."""
        entity = _make_task(status=TaskStatus.PENDING)
        _apply_task_update(entity, {"status": "in_progress"})
        assert entity.status == TaskStatus.IN_PROGRESS

    def test_task_status_blocked_can_go_to_pending(self):
        """A blocked task can transition back to pending."""
        entity = _make_task(status=TaskStatus.BLOCKED)
        _apply_task_update(entity, {"status": "pending"})
        assert entity.status == TaskStatus.PENDING

    def test_budget_item_completed_rejects_transition(self):
        """A paid budget item cannot transition."""
        entity = _make_budget_item(status=BudgetItemStatus.PAID)
        with pytest.raises(InvalidStatusTransition):
            _apply_budget_item_update(entity, {"status": "planned"})

    def test_budget_item_valid_transition_accepted(self):
        """A planned budget item can transition to quoted."""
        entity = _make_budget_item(status=BudgetItemStatus.PLANNED)
        _apply_budget_item_update(entity, {"status": "quoted"})
        assert entity.status == BudgetItemStatus.QUOTED

    def test_vendor_req_completed_rejects_transition(self):
        """A booked vendor requirement cannot transition."""
        entity = _make_vendor_requirement(status=VendorRequirementStatus.BOOKED)
        with pytest.raises(InvalidStatusTransition):
            _apply_vendor_requirement_update(entity, {"status": "open"})

    def test_vendor_req_valid_transition_accepted(self):
        """An open vendor requirement can transition to shortlisted."""
        entity = _make_vendor_requirement(status=VendorRequirementStatus.OPEN)
        _apply_vendor_requirement_update(entity, {"status": "shortlisted"})
        assert entity.status == VendorRequirementStatus.SHORTLISTED

    def test_task_status_not_bypassed_by_direct_setattr(self):
        """Verify the entity-specific update does NOT use setattr for status."""
        entity = _make_task(status=TaskStatus.COMPLETED)
        # This should raise because COMPLETED -> PENDING is invalid.
        with pytest.raises(InvalidStatusTransition):
            _apply_task_update(entity, {"status": "pending"})
        # Entity status must remain COMPLETED.
        assert entity.status == TaskStatus.COMPLETED


# ══════════════════════════════════════════════════════════════════════
# 3. DOMAIN BYPASS — invalid field values must be rejected
# ══════════════════════════════════════════════════════════════════════


class TestDomainBypass:
    """Domain validation must be enforced for all mutable fields."""

    def test_task_empty_title_rejected(self):
        """Task title must not be blank."""
        entity = _make_task()
        with pytest.raises(WorkspaceError, match="blank"):
            _apply_task_update(entity, {"title": ""})

    def test_task_whitespace_title_rejected(self):
        """Task title must not be whitespace only."""
        entity = _make_task()
        with pytest.raises(WorkspaceError, match="blank"):
            _apply_task_update(entity, {"title": "   "})

    def test_budget_item_empty_item_rejected(self):
        """Budget item name must not be blank."""
        entity = _make_budget_item()
        with pytest.raises(WorkspaceError, match="blank"):
            _apply_budget_item_update(entity, {"item": ""})

    def test_budget_item_negative_estimated_cost_rejected(self):
        """Estimated cost must not be negative."""
        entity = _make_budget_item()
        with pytest.raises(WorkspaceError, match="negative"):
            _apply_budget_item_update(entity, {"estimated_cost": "-100"})

    def test_budget_item_negative_actual_cost_rejected(self):
        """Actual cost must not be negative."""
        entity = _make_budget_item()
        with pytest.raises(WorkspaceError, match="negative"):
            _apply_budget_item_update(entity, {"actual_cost": "-50"})

    def test_vendor_req_empty_title_rejected(self):
        """Vendor requirement title must not be blank."""
        entity = _make_vendor_requirement()
        with pytest.raises(WorkspaceError, match="blank"):
            _apply_vendor_requirement_update(entity, {"title": ""})

    def test_vendor_req_budget_range_invalid_rejected(self):
        """minimum_budget must not exceed maximum_budget."""
        entity = _make_vendor_requirement(
            minimum_budget=Money("50000"),
            maximum_budget=Money("100000"),
        )
        # Setting minimum_budget above maximum_budget must be rejected.
        with pytest.raises(WorkspaceError, match="must not exceed"):
            _apply_vendor_requirement_update(entity, {"minimum_budget": "200000"})

    def test_vendor_req_negative_budget_rejected(self):
        """Budget must not be negative."""
        entity = _make_vendor_requirement()
        with pytest.raises(WorkspaceError, match="negative"):
            _apply_vendor_requirement_update(entity, {"minimum_budget": "-100"})


# ══════════════════════════════════════════════════════════════════════
# 4. CROSS-EVENT — resource from Event A must not be updated via Event B
# ══════════════════════════════════════════════════════════════════════


class TestCrossEventProtection:
    """Cross-event resource updates must be rejected."""

    def test_update_rejects_item_from_different_event(self):
        """update_workspace_item must check entity.event_id == cmd.event_id."""
        from application.events.workspace.command_handlers.generic_crud import (
            update_workspace_item,
        )

        handler = _make_handler()
        event_a = uuid.uuid4()
        event_b = uuid.uuid4()
        item_id = uuid.uuid4()

        # Entity belongs to Event A.
        entity = _make_task(event_id=event_a, id=item_id)
        handler.task_repo.get_by_id.return_value = entity

        cmd = UpdateWorkspaceItemCommand(
            event_id=event_b,  # Request from Event B context
            actor_id=uuid.uuid4(),
            item_id=item_id,
            model_name="eventtask",
            data={"title": "Hijacked"},
        )

        with pytest.raises(ValueError, match="not found"):
            update_workspace_item(handler, cmd)

    def test_update_rejects_nonexistent_item(self):
        """update_workspace_item must reject items that don't exist."""
        from application.events.workspace.command_handlers.generic_crud import (
            update_workspace_item,
        )

        handler = _make_handler()
        handler.task_repo.get_by_id.return_value = None

        cmd = UpdateWorkspaceItemCommand(
            event_id=uuid.uuid4(),
            actor_id=uuid.uuid4(),
            item_id=uuid.uuid4(),
            model_name="eventtask",
            data={"title": "Ghost"},
        )

        with pytest.raises(ValueError, match="not found"):
            update_workspace_item(handler, cmd)


# ══════════════════════════════════════════════════════════════════════
# 5. OWNERSHIP — non-owner must be rejected
# ══════════════════════════════════════════════════════════════════════


class TestOwnershipProtection:
    """Only the event owner may update workspace items."""

    def test_update_requires_owner(self):
        """update_workspace_item must call _require_owner."""
        from application.events.workspace.command_handlers.generic_crud import (
            update_workspace_item,
        )

        handler = _make_handler()
        handler._require_owner.side_effect = WorkspaceError("Not owner")

        cmd = UpdateWorkspaceItemCommand(
            event_id=uuid.uuid4(),
            actor_id=uuid.uuid4(),
            item_id=uuid.uuid4(),
            model_name="eventtask",
            data={"title": "Try to update"},
        )

        with pytest.raises(WorkspaceError, match="Not owner"):
            update_workspace_item(handler, cmd)

    def test_create_requires_owner(self):
        """create_workspace_item must call _require_owner."""
        from application.events.workspace.command_handlers.generic_crud import (
            create_workspace_item,
        )
        from application.events.workspace.commands import CreateWorkspaceItemCommand

        handler = _make_handler()
        handler._require_owner.side_effect = WorkspaceError("Not owner")

        cmd = CreateWorkspaceItemCommand(
            event_id=uuid.uuid4(),
            actor_id=uuid.uuid4(),
            model_name="eventtask",
            data={"title": "Task"},
        )

        with pytest.raises(WorkspaceError, match="Not owner"):
            create_workspace_item(handler, cmd)

    def test_delete_requires_owner(self):
        """delete_workspace_item must call _require_owner."""
        from application.events.workspace.command_handlers.generic_crud import (
            delete_workspace_item,
        )
        from application.events.workspace.commands import DeleteWorkspaceItemCommand

        handler = _make_handler()
        handler._require_owner.side_effect = WorkspaceError("Not owner")

        cmd = DeleteWorkspaceItemCommand(
            event_id=uuid.uuid4(),
            actor_id=uuid.uuid4(),
            item_id=uuid.uuid4(),
            model_name="eventtask",
        )

        with pytest.raises(WorkspaceError, match="Not owner"):
            delete_workspace_item(handler, cmd)


# ══════════════════════════════════════════════════════════════════════
# 6. CONCURRENCY — stale version must be rejected
# ══════════════════════════════════════════════════════════════════════


class TestConcurrencyProtection:
    """Optimistic locking must reject stale versions."""

    def test_stale_version_rejected(self):
        """Version mismatch must raise ConcurrencyConflict."""
        entity = _make_task(version=5)
        with pytest.raises(ConcurrencyConflict):
            check_version(entity, expected_version=3)

    def test_matching_version_accepted(self):
        """Matching version must not raise."""
        entity = _make_task(version=5)
        # Should not raise.
        check_version(entity, expected_version=5)

    def test_update_checks_version_when_provided(self):
        """update_workspace_item must check version when expected_version is set."""
        from application.events.workspace.command_handlers.generic_crud import (
            update_workspace_item,
        )

        handler = _make_handler()
        event_id = uuid.uuid4()
        entity = _make_task(event_id=event_id, version=3)
        handler.task_repo.get_by_id.return_value = entity
        handler._check_version.side_effect = ConcurrencyConflict("Stale")

        cmd = UpdateWorkspaceItemCommand(
            event_id=event_id,
            actor_id=uuid.uuid4(),
            item_id=entity.id,
            model_name="eventtask",
            data={"title": "Updated"},
            expected_version=1,  # Stale version
        )

        with pytest.raises(ConcurrencyConflict):
            update_workspace_item(handler, cmd)

    def test_update_skips_version_check_when_none(self):
        """When expected_version is None, version check is skipped."""
        from application.events.workspace.command_handlers.generic_crud import (
            update_workspace_item,
        )

        handler = _make_handler()
        event_id = uuid.uuid4()
        actor_id = uuid.uuid4()
        entity = _make_task(event_id=event_id, version=3)
        handler.task_repo.get_by_id.return_value = entity
        handler.task_repo.save.return_value = entity

        cmd = UpdateWorkspaceItemCommand(
            event_id=event_id,
            actor_id=actor_id,
            item_id=entity.id,
            model_name="eventtask",
            data={"title": "Updated"},
            expected_version=None,
        )

        result = update_workspace_item(handler, cmd)
        # Version check should not have been called.
        handler._check_version.assert_not_called()
        # Entity should have been saved.
        handler.task_repo.save.assert_called_once()


# ══════════════════════════════════════════════════════════════════════
# 7. DOMAIN METHOD USAGE — verify Domain methods are called
# ══════════════════════════════════════════════════════════════════════


class TestDomainMethodUsage:
    """Verify that entity-specific updates route through Domain methods."""

    def test_task_status_uses_transition_status(self):
        """Status update must go through transition_status, not setattr."""
        entity = _make_task(status=TaskStatus.PENDING)
        old_version = entity.version
        _apply_task_update(entity, {"status": "in_progress"})
        assert entity.status == TaskStatus.IN_PROGRESS
        # transition_status increments version.
        assert entity.version > old_version

    def test_task_due_date_uses_set_due_date(self):
        """Due date update must go through set_due_date method."""
        entity = _make_task(due_date=None)
        new_date = date(2027, 12, 25)
        _apply_task_update(entity, {"due_date": new_date})
        assert entity.due_date == new_date

    def test_task_assignment_uses_assign_method(self):
        """Assignment update must go through assign method."""
        entity = _make_task(assigned_to=None)
        new_assignee = uuid.uuid4()
        _apply_task_update(entity, {"assigned_to": new_assignee})
        assert entity.assigned_to == new_assignee

    def test_task_clear_assignment_uses_assign_method(self):
        """Clearing assignment must go through assign method."""
        entity = _make_task(assigned_to=uuid.uuid4())
        _apply_task_update(entity, {"assigned_to": None})
        assert entity.assigned_to is None

    def test_budget_actual_cost_uses_record_actual_cost(self):
        """Actual cost update must go through record_actual_cost method."""
        entity = _make_budget_item(actual_cost=None)
        _apply_budget_item_update(entity, {"actual_cost": "50000"})
        assert entity.actual_cost == Money("50000")

    def test_budget_clear_actual_cost(self):
        """Clearing actual cost must work."""
        entity = _make_budget_item(actual_cost=Money("50000"))
        _apply_budget_item_update(entity, {"actual_cost": None})
        assert entity.actual_cost is None

    def test_task_metadata_uses_update_metadata(self):
        """Metadata fields must go through update_metadata method."""
        entity = _make_task(title="Old", description="Old desc", notes="Old notes")
        _apply_task_update(entity, {
            "title": "New",
            "description": "New desc",
            "notes": "New notes",
            "order": 5,
        })
        assert entity.title == "New"
        assert entity.description == "New desc"
        assert entity.notes == "New notes"
        assert entity.order == 5

    def test_budget_metadata_uses_update_metadata(self):
        """Budget metadata must go through update_metadata method."""
        entity = _make_budget_item(category="old", item="Old item")
        _apply_budget_item_update(entity, {
            "category": "new",
            "item": "New item",
            "notes": "Updated",
        })
        assert entity.category == "new"
        assert entity.item == "New item"
        assert entity.notes == "Updated"

    def test_vendor_req_metadata_uses_update_metadata(self):
        """Vendor requirement metadata must go through update_metadata method."""
        entity = _make_vendor_requirement(title="Old title")
        _apply_vendor_requirement_update(entity, {
            "title": "New title",
            "description": "Updated desc",
            "notes": "Updated notes",
        })
        assert entity.title == "New title"
        assert entity.description == "Updated desc"
        assert entity.notes == "Updated notes"


# ══════════════════════════════════════════════════════════════════════
# 8. VERSION INCREMENT — verify correct version behavior
# ══════════════════════════════════════════════════════════════════════


class TestVersionIncrement:
    """Verify version is incremented correctly for different update types."""

    def test_metadata_only_update_increments_version(self):
        """Metadata-only update should increment version."""
        entity = _make_task(version=1)
        _apply_task_update(entity, {"title": "New title"})
        assert entity.version == 2

    def test_status_only_update_increments_version(self):
        """Status-only update should increment version via Domain method."""
        entity = _make_task(status=TaskStatus.PENDING, version=1)
        _apply_task_update(entity, {"status": "in_progress"})
        # transition_status increments version once.
        assert entity.version == 2

    def test_combined_update_increments_version_twice(self):
        """Combined status + metadata update increments version twice
        (once from Domain method, once from update_metadata)."""
        entity = _make_task(status=TaskStatus.PENDING, version=1)
        _apply_task_update(entity, {"status": "in_progress", "title": "New"})
        # transition_status (+1) + update_metadata (+1) = 2
        assert entity.version == 3

    def test_empty_data_increments_version(self):
        """Empty data still increments version for consistency."""
        entity = _make_task(version=1)
        _apply_task_update(entity, {})
        assert entity.version == 2

    def test_budget_status_update_increments_version(self):
        """Budget status update increments version via Domain method."""
        entity = _make_budget_item(status=BudgetItemStatus.PLANNED, version=1)
        _apply_budget_item_update(entity, {"status": "quoted"})
        assert entity.version == 2

    def test_vendor_req_status_update_increments_version(self):
        """Vendor requirement status update increments version."""
        entity = _make_vendor_requirement(
            status=VendorRequirementStatus.OPEN, version=1
        )
        _apply_vendor_requirement_update(entity, {"status": "shortlisted"})
        assert entity.version == 2


# ══════════════════════════════════════════════════════════════════════
# 9. STATIC VERIFICATION — no dynamic mutation patterns
# ══════════════════════════════════════════════════════════════════════


class TestStaticVerification:
    """Verify no unsafe dynamic mutation patterns exist in the codebase."""

    def test_no_setattr_in_generic_crud(self):
        """generic_crud.py must not use setattr for business-sensitive fields.

        setattr is only acceptable for safe metadata fields (title, description,
        notes, order, location, etc.) that have no Domain method.
        Status, assigned_to, due_date, actual_cost MUST use Domain methods.
        """
        import inspect
        from application.events.workspace.command_handlers import generic_crud

        source = inspect.getsource(generic_crud)
        # Business-sensitive fields that MUST NOT use setattr.
        _BUSINESS_FIELDS = ("status", "assigned_to", "due_date", "actual_cost")
        lines = source.split("\n")
        for i, line in enumerate(lines, 1):
            stripped = line.strip()
            # Skip comments and strings.
            if stripped.startswith("#") or stripped.startswith('"""'):
                continue
            if "setattr(" in stripped:
                # Check that setattr is not used for business fields.
                for field in _BUSINESS_FIELDS:
                    assert field not in stripped, (
                        f"generic_crud.py line {i} uses setattr for business field '{field}': {stripped}"
                    )

    def test_no_dict_mutation_in_generic_crud(self):
        """generic_crud.py must not use __dict__ for entity mutation."""
        import inspect
        from application.events.workspace.command_handlers import generic_crud

        source = inspect.getsource(generic_crud)
        lines = source.split("\n")
        for i, line in enumerate(lines, 1):
            stripped = line.strip()
            if stripped.startswith("#"):
                continue
            assert "__dict__[" not in stripped, (
                f"generic_crud.py line {i} contains __dict__ mutation: {stripped}"
            )

    def test_no_vars_mutation_in_generic_crud(self):
        """generic_crud.py must not use vars() for entity mutation."""
        import inspect
        from application.events.workspace.command_handlers import generic_crud

        source = inspect.getsource(generic_crud)
        lines = source.split("\n")
        for i, line in enumerate(lines, 1):
            stripped = line.strip()
            if stripped.startswith("#"):
                continue
            assert "vars(" not in stripped, (
                f"generic_crud.py line {i} contains vars() mutation: {stripped}"
            )

    def test_no_application_to_interface_import(self):
        """Application layer must not import from Interface."""
        import inspect
        from application.events.workspace.command_handlers import generic_crud

        source = inspect.getsource(generic_crud)
        assert "from interface" not in source
        assert "import interface" not in source

    def test_no_application_to_infrastructure_import(self):
        """Application layer must not import from Infrastructure."""
        import inspect
        from application.events.workspace.command_handlers import generic_crud

        source = inspect.getsource(generic_crud)
        assert "from infrastructure" not in source
        assert "import infrastructure" not in source


# ══════════════════════════════════════════════════════════════════════
# 10. UNSUPPORTED MODEL — must reject unknown models
# ══════════════════════════════════════════════════════════════════════


class TestUnsupportedModel:
    """Unknown model names must be rejected with clear errors."""

    def test_update_rejects_unknown_model(self):
        """update_workspace_item must reject unsupported model names."""
        from application.events.workspace.command_handlers.generic_crud import (
            update_workspace_item,
        )

        handler = _make_handler()
        cmd = UpdateWorkspaceItemCommand(
            event_id=uuid.uuid4(),
            actor_id=uuid.uuid4(),
            item_id=uuid.uuid4(),
            model_name="nonexistent_model",
            data={"title": "Test"},
        )

        with pytest.raises(ValueError, match="Unsupported workspace model"):
            update_workspace_item(handler, cmd)

    def test_update_rejects_entity_without_handler(self):
        """update_workspace_item must reject models without registered handlers."""
        from application.events.workspace.command_handlers.generic_crud import (
            update_workspace_item,
        )

        handler = _make_handler()
        # Stage is in _repo_map but NOT in _UPDATE_APPLIERS.
        entity = EventStage(
            id=uuid.uuid4(),
            event_id=uuid.uuid4(),
            name="Planning",
            slug="planning",
        )
        handler.stage_repo.get_by_id.return_value = entity

        cmd = UpdateWorkspaceItemCommand(
            event_id=entity.event_id,
            actor_id=uuid.uuid4(),
            item_id=entity.id,
            model_name="eventstage",
            data={"name": "New Name"},
        )

        with pytest.raises(ValueError, match="No update handler registered"):
            update_workspace_item(handler, cmd)


# ══════════════════════════════════════════════════════════════════════
# 11. EDGE CASES — combined updates and partial data
# ══════════════════════════════════════════════════════════════════════


class TestEdgeCases:
    """Test combined updates, partial data, and edge cases."""

    def test_task_combined_status_and_metadata(self):
        """Status and metadata can be updated together."""
        entity = _make_task(status=TaskStatus.PENDING, title="Old")
        _apply_task_update(entity, {"status": "in_progress", "title": "New"})
        assert entity.status == TaskStatus.IN_PROGRESS
        assert entity.title == "New"

    def test_task_only_metadata_fields_updated(self):
        """Only metadata fields are updated when no status/assignment/due_date."""
        entity = _make_task(title="Old", description="Old", notes="Old", order=0)
        _apply_task_update(entity, {"title": "New", "order": 5})
        assert entity.title == "New"
        assert entity.description == "Old"  # Unchanged
        assert entity.notes == "Old"  # Unchanged
        assert entity.order == 5

    def test_budget_item_combined_status_and_metadata(self):
        """Status and metadata can be updated together for budget items."""
        entity = _make_budget_item(
            status=BudgetItemStatus.PLANNED, item="Old cake"
        )
        _apply_budget_item_update(entity, {"status": "quoted", "item": "New cake"})
        assert entity.status == BudgetItemStatus.QUOTED
        assert entity.item == "New cake"

    def test_vendor_req_combined_status_and_metadata(self):
        """Status and metadata can be updated together for vendor requirements."""
        entity = _make_vendor_requirement(
            status=VendorRequirementStatus.OPEN, title="Old"
        )
        _apply_vendor_requirement_update(entity, {
            "status": "shortlisted",
            "title": "New",
        })
        assert entity.status == VendorRequirementStatus.SHORTLISTED
        assert entity.title == "New"

    def test_task_empty_data_no_side_effects(self):
        """Empty data should not modify the entity (except version)."""
        entity = _make_task(version=5)
        old_status = entity.status
        old_title = entity.title
        _apply_task_update(entity, {})
        assert entity.status == old_status
        assert entity.title == old_title
        assert entity.version == 6  # Only version bumped

    def test_budget_item_clear_minimum_budget(self):
        """Clearing minimum_budget to None should work."""
        entity = _make_vendor_requirement(minimum_budget=Money("50000"))
        _apply_vendor_requirement_update(entity, {"minimum_budget": None})
        assert entity.minimum_budget is None

    def test_budget_item_clear_maximum_budget(self):
        """Clearing maximum_budget to None should work."""
        entity = _make_vendor_requirement(maximum_budget=Money("200000"))
        _apply_vendor_requirement_update(entity, {"maximum_budget": None})
        assert entity.maximum_budget is None


# ══════════════════════════════════════════════════════════════════════
# 12. QUESTION ANSWER PATCH — answer field update
# ══════════════════════════════════════════════════════════════════════


class TestQuestionAnswerPatch:
    """EventQuestionAnswer PATCH should support answer updates."""

    def test_answer_recorded_via_domain_method(self):
        """Answer must go through record_answer() Domain method."""
        entity = _make_question_answer(answer=None)
        _apply_question_answer_update(entity, {"answer": "Black tie"})
        assert entity.answer == "Black tie"
        assert entity.version == 2

    def test_answer_cleared(self):
        """Answer can be cleared to None."""
        entity = _make_question_answer(answer="Old answer")
        _apply_question_answer_update(entity, {"answer": None})
        assert entity.answer is None
        assert entity.version == 2

    def test_empty_data_no_side_effects(self):
        """Empty data should not modify the entity."""
        entity = _make_question_answer(version=3)
        _apply_question_answer_update(entity, {})
        assert entity.version == 4  # Only version bumped

    def test_returns_no_domain_events(self):
        """Q&A updates should not produce Domain Events."""
        entity = _make_question_answer()
        events = _apply_question_answer_update(entity, {"answer": "Yes"})
        assert events == []


# ══════════════════════════════════════════════════════════════════════
# 13. TIMELINE ITEM PATCH — metadata and status updates
# ══════════════════════════════════════════════════════════════════════


class TestTimelineItemPatch:
    """EventTimelineItem PATCH should support metadata and status updates."""

    def test_status_valid_transition(self):
        """PLANNED -> COMPLETED is a valid transition."""
        entity = _make_timeline_item(status=TimelineItemStatus.PLANNED)
        events = _apply_timeline_item_update(entity, {"status": "completed"})
        assert entity.status == TimelineItemStatus.COMPLETED
        assert len(events) == 1
        assert isinstance(events[0], TimelineItemCompleted)

    def test_status_invalid_transition_rejected(self):
        """COMPLETED -> PLANNED is invalid."""
        entity = _make_timeline_item(status=TimelineItemStatus.COMPLETED)
        with pytest.raises(InvalidStatusTransition):
            _apply_timeline_item_update(entity, {"status": "planned"})

    def test_metadata_update(self):
        """Title, location, description, order can be updated."""
        entity = _make_timeline_item()
        events = _apply_timeline_item_update(entity, {
            "title": "Reception",
            "location": "Ballroom",
            "description": "Dinner and dancing",
            "order": 5,
        })
        assert entity.title == "Reception"
        assert entity.location == "Ballroom"
        assert entity.description == "Dinner and dancing"
        assert entity.order == 5
        assert events == []  # No status change = no events

    def test_schedule_uses_domain_method(self):
        """scheduled_at must go through schedule() Domain method."""
        from datetime import datetime
        entity = _make_timeline_item(scheduled_at=None)
        new_time = datetime(2027, 8, 20, 14, 0, 0)
        _apply_timeline_item_update(entity, {"scheduled_at": new_time})
        assert entity.scheduled_at == new_time

    def test_combined_status_and_metadata(self):
        """Status and metadata can be updated together."""
        entity = _make_timeline_item(
            status=TimelineItemStatus.PLANNED, title="Old"
        )
        events = _apply_timeline_item_update(entity, {
            "status": "completed",
            "title": "New",
        })
        assert entity.status == TimelineItemStatus.COMPLETED
        assert entity.title == "New"
        assert len(events) == 1


# ══════════════════════════════════════════════════════════════════════
# 14. DOCUMENT PATCH — metadata with URL validation
# ══════════════════════════════════════════════════════════════════════


class TestDocumentPatch:
    """EventDocument PATCH should support metadata updates with SSRF protection."""

    def test_title_update(self):
        """Document title can be updated."""
        entity = _make_document()
        _apply_document_update(entity, {"title": "New Contract.pdf"})
        assert entity.title == "New Contract.pdf"
        assert entity.version == 2

    def test_notes_update(self):
        """Document notes can be updated."""
        entity = _make_document()
        _apply_document_update(entity, {"notes": "Updated notes"})
        assert entity.notes == "Updated notes"

    def test_file_url_valid(self):
        """Valid HTTPS URL should be accepted."""
        entity = _make_document()
        _apply_document_update(entity, {"file_url": "https://storage.example.com/new.pdf"})
        assert entity.file_url == "https://storage.example.com/new.pdf"

    def test_file_url_http_rejected(self):
        """HTTP URL should be rejected (SSRF protection)."""
        from domain.events.workspace.errors import InvalidDocumentURL
        entity = _make_document()
        with pytest.raises(InvalidDocumentURL):
            _apply_document_update(entity, {"file_url": "http://evil.com/steal.pdf"})

    def test_file_url_javascript_rejected(self):
        """JavaScript URL should be rejected."""
        from domain.events.workspace.errors import InvalidDocumentURL
        entity = _make_document()
        with pytest.raises(InvalidDocumentURL):
            _apply_document_update(entity, {"file_url": "javascript:alert(1)"})

    def test_returns_no_domain_events(self):
        """Document updates should not produce Domain Events."""
        entity = _make_document()
        events = _apply_document_update(entity, {"title": "Updated"})
        assert events == []

    def test_empty_data_no_side_effects(self):
        """Empty data should not modify the entity."""
        entity = _make_document(version=3)
        _apply_document_update(entity, {})
        assert entity.version == 3  # No change


# ══════════════════════════════════════════════════════════════════════
# 15. DOMAIN EVENT CONSISTENCY — status changes produce events
# ══════════════════════════════════════════════════════════════════════


class TestDomainEventConsistency:
    """Verify status changes through generic CRUD produce Domain Events."""

    def test_task_status_change_produces_event(self):
        """Task status change must produce TaskStatusChanged event."""
        entity = _make_task(status=TaskStatus.PENDING)
        events = _apply_task_update(entity, {"status": "in_progress"})
        assert len(events) == 1
        assert isinstance(events[0], TaskStatusChanged)
        assert events[0].old_status == "pending"
        assert events[0].new_status == "in_progress"
        assert events[0].task_id == entity.id
        assert events[0].event_id == entity.event_id

    def test_task_assignment_produces_event(self):
        """Task assignment must produce TaskAssigned event."""
        entity = _make_task(assigned_to=None)
        assignee = uuid.uuid4()
        events = _apply_task_update(entity, {"assigned_to": assignee})
        assert len(events) == 1
        assert isinstance(events[0], TaskAssigned)
        assert events[0].assigned_to == assignee
        assert events[0].task_id == entity.id

    def test_task_clear_assignment_no_event(self):
        """Clearing task assignment should not produce an event."""
        entity = _make_task(assigned_to=uuid.uuid4())
        events = _apply_task_update(entity, {"assigned_to": None})
        assert len(events) == 0

    def test_budget_status_change_produces_event(self):
        """Budget status change must produce BudgetItemStatusChanged event."""
        entity = _make_budget_item(status=BudgetItemStatus.PLANNED)
        events = _apply_budget_item_update(entity, {"status": "quoted"})
        assert len(events) == 1
        assert isinstance(events[0], BudgetItemStatusChanged)
        assert events[0].old_status == "planned"
        assert events[0].new_status == "quoted"

    def test_vendor_req_status_change_produces_event(self):
        """Vendor requirement status change must produce VendorRequirementStatusChanged event."""
        entity = _make_vendor_requirement(status=VendorRequirementStatus.OPEN)
        events = _apply_vendor_requirement_update(entity, {"status": "shortlisted"})
        assert len(events) == 1
        assert isinstance(events[0], VendorRequirementStatusChanged)
        assert events[0].old_status == "open"
        assert events[0].new_status == "shortlisted"

    def test_metadata_only_no_status_event(self):
        """Metadata-only updates should not produce status events."""
        entity = _make_task(status=TaskStatus.PENDING)
        events = _apply_task_update(entity, {"title": "New title"})
        assert len(events) == 0

    def test_combined_status_and_metadata_produces_one_event(self):
        """Combined status + metadata should produce exactly one status event."""
        entity = _make_task(status=TaskStatus.PENDING)
        events = _apply_task_update(entity, {
            "status": "in_progress",
            "title": "New",
        })
        assert len(events) == 1
        assert isinstance(events[0], TaskStatusChanged)

    def test_empty_data_produces_no_events(self):
        """Empty data should produce no events."""
        entity = _make_task()
        events = _apply_task_update(entity, {})
        assert events == []


# ══════════════════════════════════════════════════════════════════════
# 16. GENERIC CRUD UPDATE WITH EVENT DISPATCH
# ══════════════════════════════════════════════════════════════════════


class TestGenericCrudEventDispatch:
    """Verify update_workspace_item dispatches Domain Events after persistence."""

    def test_task_status_change_dispatches_event(self):
        """Task status change through generic CRUD must dispatch event."""
        from application.events.workspace.command_handlers.generic_crud import (
            update_workspace_item,
        )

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

        update_workspace_item(handler, cmd)

        # Verify event was dispatched.
        handler.event_dispatcher.dispatch.assert_called_once()
        event = handler.event_dispatcher.dispatch.call_args[0][0]
        assert isinstance(event, TaskStatusChanged)
        assert event.old_status == "pending"
        assert event.new_status == "in_progress"

    def test_budget_status_change_dispatches_event(self):
        """Budget status change through generic CRUD must dispatch event."""
        from application.events.workspace.command_handlers.generic_crud import (
            update_workspace_item,
        )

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

        update_workspace_item(handler, cmd)

        handler.event_dispatcher.dispatch.assert_called_once()
        event = handler.event_dispatcher.dispatch.call_args[0][0]
        assert isinstance(event, BudgetItemStatusChanged)

    def test_metadata_only_no_event_dispatch(self):
        """Metadata-only update should not dispatch any events."""
        from application.events.workspace.command_handlers.generic_crud import (
            update_workspace_item,
        )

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

    def test_qa_answer_update_no_event_dispatch(self):
        """Q&A answer update should not dispatch events."""
        from application.events.workspace.command_handlers.generic_crud import (
            update_workspace_item,
        )

        handler = _make_handler()
        event_id = uuid.uuid4()
        entity = _make_question_answer(event_id=event_id)
        handler.qa_repo.get_by_id.return_value = entity
        handler.qa_repo.save.return_value = entity

        cmd = UpdateWorkspaceItemCommand(
            event_id=event_id,
            actor_id=uuid.uuid4(),
            item_id=entity.id,
            model_name="eventquestionanswer",
            data={"answer": "Yes"},
            expected_version=None,
        )

        update_workspace_item(handler, cmd)

        handler.event_dispatcher.dispatch.assert_not_called()
