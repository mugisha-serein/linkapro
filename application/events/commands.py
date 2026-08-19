"""Commands for event planning module."""

import uuid
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal


@dataclass(frozen=True)
class CreateEventCommand:
    planner_id: uuid.UUID
    name: str
    event_type: str
    event_date: date
    venue: str | None = None
    expected_guests: int = 0
    total_budget: Decimal = Decimal("0.0")


@dataclass(frozen=True)
class UpdateEventCommand:
    event_id: uuid.UUID
    name: str | None = None
    event_type: str | None = None
    event_date: date | None = None
    venue: str | None = None
    expected_guests: int | None = None
    total_budget: Decimal | None = None


@dataclass(frozen=True)
class TransitionEventStatusCommand:
    event_id: uuid.UUID
    target_status: str


@dataclass(frozen=True)
class DeleteEventCommand:
    event_id: uuid.UUID


@dataclass(frozen=True)
class CreateChecklistCommand:
    event_id: uuid.UUID
    name: str


@dataclass(frozen=True)
class AddChecklistItemCommand:
    checklist_id: uuid.UUID
    description: str
    due_date: date | None = None
    assigned_to: str | None = None


@dataclass(frozen=True)
class UpdateChecklistItemCommand:
    item_id: uuid.UUID
    description: str | None = None
    status: str | None = None
    due_date: date | None = None
    assigned_to: str | None = None


@dataclass(frozen=True)
class AddBudgetLineCommand:
    event_id: uuid.UUID
    category: str
    description: str
    estimated_cost: Decimal
    actual_cost: Decimal | None = None
    notes: str | None = None


@dataclass(frozen=True)
class UpdateBudgetLineCommand:
    line_id: uuid.UUID
    estimated_cost: Decimal | None = None
    actual_cost: Decimal | None = None
    notes: str | None = None


@dataclass(frozen=True)
class AddGuestCommand:
    event_id: uuid.UUID
    full_name: str
    email: str | None = None
    phone: str | None = None
    dietary_restrictions: list[str] = field(default_factory=list)
    plus_one: bool = False
    notes: str | None = None


@dataclass(frozen=True)
class UpdateGuestCommand:
    guest_id: uuid.UUID
    full_name: str | None = None
    email: str | None = None
    phone: str | None = None
    rsvp_status: str | None = None
    dietary_restrictions: list[str] | None = None
    plus_one: bool | None = None
    table_assignment: str | None = None
    notes: str | None = None


@dataclass(frozen=True)
class AddTimelineBlockCommand:
    event_id: uuid.UUID
    title: str
    start_time: datetime
    end_time: datetime
    description: str | None = None
    location: str | None = None
