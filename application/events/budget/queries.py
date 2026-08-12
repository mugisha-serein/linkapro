import uuid
from dataclasses import dataclass


@dataclass(frozen=True)
class GetBudgetSummaryQuery:
    event_id: uuid.UUID
