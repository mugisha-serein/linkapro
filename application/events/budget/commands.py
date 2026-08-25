"""Commands for the budget aggregate."""

import uuid
from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class AddBudgetLineCommand:
    event_id: uuid.UUID
    actor_id: uuid.UUID
    category: str
    description: str
    estimated_cost: Decimal
    actual_cost: Decimal | None = None
    notes: str | None = None


@dataclass(frozen=True)
class UpdateBudgetLineCommand:
    event_id: uuid.UUID
    line_id: uuid.UUID
    actor_id: uuid.UUID
    estimated_cost: Decimal | None = None
    actual_cost: Decimal | None = None
    notes: str | None = None


@dataclass(frozen=True)
class DeleteBudgetLineCommand:
    event_id: uuid.UUID
    line_id: uuid.UUID
    actor_id: uuid.UUID
