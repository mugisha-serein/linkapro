"""Commands for the workspace application module."""

import uuid
from dataclasses import dataclass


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
