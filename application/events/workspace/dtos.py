"""DTOs for the workspace application module."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class StageDTO:
    id: uuid.UUID
    event_id: uuid.UUID
    name: str
    slug: str
    description: str
    status: str
    order: int
    version: int


@dataclass(frozen=True)
class TaskDTO:
    id: uuid.UUID
    event_id: uuid.UUID
    stage_id: uuid.UUID | None
    title: str
    description: str
    status: str
    assigned_to: uuid.UUID | None
    due_date: datetime | None
    order: int
    version: int


@dataclass(frozen=True)
class BudgetItemDTO:
    id: uuid.UUID
    event_id: uuid.UUID
    stage_id: uuid.UUID | None
    name: str
    description: str
    status: str
    estimated_cost: str
    actual_cost: str | None
    currency: str
    order: int
    version: int
