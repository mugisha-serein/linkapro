"""Tests for workspace DTO correctness, mapper accuracy, and authorization.

Covers:
- BudgetItemDTO mapper (Task 1)
- VendorRequirementDTO mapper (Task 2)
- Workspace authorization (Task 3)
- QuestionAnswerRepository contract (Task 10)
"""

import uuid
from datetime import date, datetime
from decimal import Decimal

import pytest

from application.events.workspace.dtos import (
    BudgetItemDTO,
    StageDTO,
    TaskDTO,
    VendorRequirementDTO,
)
from application.events.workspace.mappers import (
    to_budget_item_dto,
    to_stage_dto,
    to_task_dto,
    to_vendor_requirement_dto,
)
from domain.events.shared.money import Money
from domain.events.workspace.entity import (
    EventBudgetItem,
    EventStage,
    EventTask,
    EventVendorRequirement,
)
from domain.events.workspace.value_objects import (
    BudgetItemStatus,
    StageStatus,
    TaskStatus,
    VendorRequirementStatus,
)


# ── BudgetItemDTO mapper tests (Task 1) ─────────────────────────────


class TestBudgetItemDTOMapper:
    """Verify to_budget_item_dto maps real Domain entity fields correctly."""

    def _make_entity(self, **overrides):
        defaults = {
            "id": uuid.uuid4(),
            "event_id": uuid.uuid4(),
            "stage_id": uuid.uuid4(),
            "category": "catering",
            "item": "Wedding cake",
            "estimated_cost": Money("150000"),
            "actual_cost": Money("120000"),
            "status": BudgetItemStatus.QUOTED,
            "notes": "Premium tier",
            "order": 3,
            "version": 2,
        }
        defaults.update(overrides)
        return EventBudgetItem(**defaults)

    def test_maps_all_fields(self):
        entity = self._make_entity()
        dto = to_budget_item_dto(entity)

        assert isinstance(dto, BudgetItemDTO)
        assert dto.id == entity.id
        assert dto.event_id == entity.event_id
        assert dto.stage_id == entity.stage_id
        assert dto.category == "catering"
        assert dto.item == "Wedding cake"
        assert dto.status == "quoted"
        assert dto.estimated_cost == "150000"
        assert dto.actual_cost == "120000"
        assert dto.notes == "Premium tier"
        assert dto.order == 3
        assert dto.version == 2

    def test_status_is_string_value(self):
        entity = self._make_entity(status=BudgetItemStatus.PAID)
        dto = to_budget_item_dto(entity)
        assert dto.status == "paid"
        assert isinstance(dto.status, str)

    def test_money_serialization(self):
        entity = self._make_entity(
            estimated_cost=Money("0"),
            actual_cost=None,
        )
        dto = to_budget_item_dto(entity)
        assert dto.estimated_cost == "0"
        assert dto.actual_cost is None

    def test_actual_cost_none(self):
        entity = self._make_entity(actual_cost=None)
        dto = to_budget_item_dto(entity)
        assert dto.actual_cost is None

    def test_frozen_dataclass(self):
        entity = self._make_entity()
        dto = to_budget_item_dto(entity)
        with pytest.raises(AttributeError):
            dto.status = "new_status"


# ── VendorRequirementDTO mapper tests (Task 2) ──────────────────────


class TestVendorRequirementDTOMapper:
    """Verify to_vendor_requirement_dto maps real Domain entity fields correctly."""

    def _make_entity(self, **overrides):
        defaults = {
            "id": uuid.uuid4(),
            "event_id": uuid.uuid4(),
            "stage_id": uuid.uuid4(),
            "category": "photography",
            "title": "Find a photographer",
            "description": "Professional wedding photographer",
            "minimum_budget": Money("50000"),
            "maximum_budget": Money("200000"),
            "status": VendorRequirementStatus.SHORTLISTED,
            "notes": "Prefer natural style",
            "order": 2,
            "version": 3,
        }
        defaults.update(overrides)
        return EventVendorRequirement(**defaults)

    def test_maps_all_fields(self):
        entity = self._make_entity()
        dto = to_vendor_requirement_dto(entity)

        assert isinstance(dto, VendorRequirementDTO)
        assert dto.id == entity.id
        assert dto.event_id == entity.event_id
        assert dto.stage_id == entity.stage_id
        assert dto.category == "photography"
        assert dto.title == "Find a photographer"
        assert dto.description == "Professional wedding photographer"
        assert dto.minimum_budget == "50000"
        assert dto.maximum_budget == "200000"
        assert dto.status == "shortlisted"
        assert dto.notes == "Prefer natural style"
        assert dto.order == 2
        assert dto.version == 3

    def test_status_is_string_value(self):
        entity = self._make_entity(status=VendorRequirementStatus.BOOKED)
        dto = to_vendor_requirement_dto(entity)
        assert dto.status == "booked"

    def test_budget_none_values(self):
        entity = self._make_entity(minimum_budget=None, maximum_budget=None)
        dto = to_vendor_requirement_dto(entity)
        assert dto.minimum_budget is None
        assert dto.maximum_budget is None

    def test_not_budget_item_dto(self):
        entity = self._make_entity()
        dto = to_vendor_requirement_dto(entity)
        assert not isinstance(dto, BudgetItemDTO)
        assert isinstance(dto, VendorRequirementDTO)


# ── Workspace authorization tests (Task 3) ──────────────────────────


class TestWorkspaceOwnerAuthorization:
    """Verify workspace is OWNER-ONLY.  Co-planners and vendors are denied."""

    def test_owner_is_authorized(self):
        """Owner (planner) should be allowed."""
        from application.events.shared.authorization import (
            require_owner,
        )

        planner_id = uuid.uuid4()
        # Should not raise.
        require_owner(event_planner_id=planner_id, actor_id=planner_id)

    def test_non_owner_is_rejected(self):
        """Non-owner should be rejected."""
        from application.events.shared.authorization import (
            AuthorizationError,
            require_owner,
        )

        planner_id = uuid.uuid4()
        other_id = uuid.uuid4()
        with pytest.raises(AuthorizationError):
            require_owner(event_planner_id=planner_id, actor_id=other_id)

    def test_workspace_query_handler_rejects_non_owner(self):
        """WorkspaceQueryHandlers._require_owner_access rejects non-owners."""
        from unittest.mock import MagicMock

        from application.events.shared.authorization import AuthorizationError
        from application.events.workspace.query_handlers import (
            WorkspaceQueryHandlers,
        )

        event_repo = MagicMock()
        collaborator_repo = MagicMock()

        planner_id = uuid.uuid4()
        other_id = uuid.uuid4()
        event_id = uuid.uuid4()

        # Mock event with planner_id.
        event = MagicMock()
        event.planner_id = planner_id
        event_repo.get_by_id.return_value = event

        handler = WorkspaceQueryHandlers(
            stage_repo=MagicMock(),
            task_repo=MagicMock(),
            budget_item_repo=MagicMock(),
            event_repo=event_repo,
        )

        # Owner should succeed.
        handler._require_owner_access(event_id, planner_id)

        # Non-owner should raise AuthorizationError.
        with pytest.raises(AuthorizationError):
            handler._require_owner_access(event_id, other_id)


# ── StageDTO mapper tests ───────────────────────────────────────────


class TestStageDTOMapper:
    def test_maps_all_fields(self):
        entity = EventStage(
            id=uuid.uuid4(),
            event_id=uuid.uuid4(),
            name="Planning",
            slug="planning",
            description="Plan the event",
            status=StageStatus.IN_PROGRESS,
            order=1,
            version=2,
        )
        dto = to_stage_dto(entity)
        assert isinstance(dto, StageDTO)
        assert dto.name == "Planning"
        assert dto.slug == "planning"
        assert dto.status == "in_progress"


# ── TaskDTO mapper tests ────────────────────────────────────────────


class TestTaskDTOMapper:
    def test_maps_all_fields(self):
        entity = EventTask(
            id=uuid.uuid4(),
            event_id=uuid.uuid4(),
            stage_id=uuid.uuid4(),
            title="Book venue",
            description="Find a venue",
            status=TaskStatus.COMPLETED,
            due_date=date(2027, 8, 1),
            assigned_to=uuid.uuid4(),
            order=1,
            version=3,
        )
        dto = to_task_dto(entity)
        assert isinstance(dto, TaskDTO)
        assert dto.title == "Book venue"
        assert dto.status == "completed"
        assert dto.due_date == date(2027, 8, 1)
        assert dto.assigned_to == entity.assigned_to
