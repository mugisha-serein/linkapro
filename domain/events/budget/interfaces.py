import uuid
from abc import ABC, abstractmethod

from domain.events.budget.entity import BudgetLine


class IBudgetLineRepository(ABC):
    @abstractmethod
    def get_by_id(self, line_id: uuid.UUID) -> BudgetLine | None: ...

    @abstractmethod
    def list_by_event(self, event_id: uuid.UUID) -> list[BudgetLine]: ...

    @abstractmethod
    def save(self, line: BudgetLine) -> BudgetLine: ...

    @abstractmethod
    def delete(self, line_id: uuid.UUID) -> None: ...

    @abstractmethod
    def sum_costs_by_event(self, event_id: uuid.UUID) -> tuple[float, float]:
        """Return (total_estimated, total_actual) for an event.

        Uses SQL aggregation to avoid N+1 queries in dashboard summaries.
        """
        ...
