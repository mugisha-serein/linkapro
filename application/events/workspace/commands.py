"""Commands for the workspace application module."""

import uuid
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal


# ── CRUD commands ─────────────────────────────────────────────────


@dataclass(frozen=True)
class CreateWorkspaceItemCommand:
    """Create a new workspace item (task, budget, vendor requirement, etc.)."""

    event_id: uuid.UUID
    actor_id: uuid.UUID
    model_name: str  # e.g., 'eventtask', 'eventbudgetitem', etc.
    data: dict = field(default_factory=dict)
    stage_id: uuid.UUID | None = None


@dataclass(frozen=True)
class UpdateWorkspaceItemCommand:
    """Update an existing workspace item."""

    event_id: uuid.UUID
    actor_id: uuid.UUID
    item_id: uuid.UUID
    model_name: str
    data: dict = field(default_factory=dict)
    expected_version: int | None = None


@dataclass(frozen=True)
class DeleteWorkspaceItemCommand:
    """Delete a workspace item."""

    event_id: uuid.UUID
    actor_id: uuid.UUID
    item_id: uuid.UUID
    model_name: str


@dataclass(frozen=True)
class UpdateStageCommand:
    """Update stage metadata (name, description, order) or transition status."""
    event_id: uuid.UUID
    actor_id: uuid.UUID
    stage_id: uuid.UUID
    data: dict = field(default_factory=dict)
    expected_version: int | None = None


@dataclass(frozen=True)
class TransitionStageStatusCommand:
    event_id: uuid.UUID
    actor_id: uuid.UUID
    stage_id: uuid.UUID
    target_status: str
    expected_version: int


@dataclass(frozen=True)
class TransitionTaskStatusCommand:
    event_id: uuid.UUID
    actor_id: uuid.UUID
    task_id: uuid.UUID
    target_status: str
    expected_version: int


@dataclass(frozen=True)
class AssignTaskCommand:
    event_id: uuid.UUID
    actor_id: uuid.UUID
    task_id: uuid.UUID
    assigned_to: uuid.UUID | None


@dataclass(frozen=True)
class TransitionBudgetItemStatusCommand:
    event_id: uuid.UUID
    actor_id: uuid.UUID
    item_id: uuid.UUID
    target_status: str
    expected_version: int


@dataclass(frozen=True)
class TransitionVendorRequirementStatusCommand:
    event_id: uuid.UUID
    actor_id: uuid.UUID
    requirement_id: uuid.UUID
    target_status: str
    expected_version: int
