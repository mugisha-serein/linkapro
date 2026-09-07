import uuid
from dataclasses import dataclass
from datetime import date, datetime

from application.events.checklists.dtos import ChecklistItemDTO


@dataclass(frozen=True)
class EventDTO:
    id: uuid.UUID
    planner_id: uuid.UUID
    name: str
    event_type: str
    event_date: date
    venue: str | None
    country: str | None = None
    currency: str | None = None
    expected_guests: int = 0
    total_budget: str = "0.0"
    created_at: datetime | None = None
    updated_at: datetime | None = None
    status: str = "active"
    is_deleted: bool = False
    vendors_count: int = 0
    progress_percent: float = 0.0


@dataclass(frozen=True)
class DashboardSummaryDTO:
    active_events_count: int
    open_tasks_count: int
    budget_usage_percent: float
    vendors_linked_count: int
    upcoming_events: list[EventDTO]
    recent_tasks: list[ChecklistItemDTO]
    vendors_counts: dict[uuid.UUID, int] | None = None
