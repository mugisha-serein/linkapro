import uuid
from dataclasses import dataclass


@dataclass(frozen=True)
class BudgetLineDTO:
    id: uuid.UUID
    event_id: uuid.UUID
    category: str
    description: str
    estimated_cost: str
    actual_cost: str | None
    notes: str | None
    currency: str = ""
