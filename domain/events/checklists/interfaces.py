import uuid
from abc import ABC, abstractmethod

from domain.events.checklists.entity import Checklist
from domain.events.checklists.item import ChecklistItem


class IChecklistRepository(ABC):
    @abstractmethod
    def get_by_id(self, checklist_id: uuid.UUID) -> Checklist | None: ...

    @abstractmethod
    def list_by_event(self, event_id: uuid.UUID) -> list[Checklist]: ...

    @abstractmethod
    def save(self, checklist: Checklist) -> Checklist: ...

    @abstractmethod
    def delete(self, checklist_id: uuid.UUID) -> None: ...


class IChecklistItemRepository(ABC):
    @abstractmethod
    def get_by_id(self, item_id: uuid.UUID) -> ChecklistItem | None: ...

    @abstractmethod
    def list_by_checklist(self, checklist_id: uuid.UUID) -> list[ChecklistItem]: ...

    @abstractmethod
    def save(self, item: ChecklistItem) -> ChecklistItem: ...

    @abstractmethod
    def delete(self, item_id: uuid.UUID) -> None: ...

    @abstractmethod
    def count_by_event(self, event_id: uuid.UUID) -> tuple[int, int]:
        """Return (total_items, completed_items) for an event.

        Uses SQL aggregation to avoid N+1 queries in dashboard summaries.
        """
        ...
