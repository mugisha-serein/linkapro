import uuid
from dataclasses import dataclass


@dataclass(frozen=True)
class BudgetLineDTO:
    id: uuid.UUID
    event_id: uuid.UUID
    category: str
    description: str
    estimated_cost: float
    actual_cost: float | None
    notes: str | None
    currency: str = ""
