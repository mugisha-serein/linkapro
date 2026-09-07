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
    category: str
    item: str
    status: str
    estimated_cost: str
    actual_cost: str | None
    notes: str
    order: int
    version: int


@dataclass(frozen=True)
class VendorRequirementDTO:
    id: uuid.UUID
    event_id: uuid.UUID
    stage_id: uuid.UUID | None
    category: str
    title: str
    description: str
    minimum_budget: str | None
    maximum_budget: str | None
    status: str
    notes: str
    order: int
    version: int


@dataclass(frozen=True)
class QuestionAnswerDTO:
    id: uuid.UUID
    event_id: uuid.UUID
    stage_id: uuid.UUID
    question: str
    answer: str | None
    version: int


@dataclass(frozen=True)
class TimelineItemDTO:
    id: uuid.UUID
    event_id: uuid.UUID
    stage_id: uuid.UUID | None
    title: str
    scheduled_at: datetime | None
    location: str
    description: str
    status: str
    order: int
    version: int


@dataclass(frozen=True)
class DocumentDTO:
    id: uuid.UUID
    event_id: uuid.UUID
    stage_id: uuid.UUID | None
    title: str
    document_type: str
    file_url: str
    notes: str
    version: int
