import uuid
from abc import ABC, abstractmethod
from datetime import date

from domain.events.checklists.entity import Checklist
from domain.events.checklists.item import ChecklistItem


class IChecklistRepository(ABC):
    @abstractmethod
    def get_by_id(self, checklist_id: uuid.UUID) -> Checklist | None:
        """Return a single checklist by ID, excluding soft-deleted records."""
        ...

    @abstractmethod
    def get_by_id_include_deleted(self, checklist_id: uuid.UUID) -> Checklist | None:
        """Return a single checklist by ID, including soft-deleted records."""
        ...

    @abstractmethod
    def list_by_event(self, event_id: uuid.UUID) -> list[Checklist]:
        """Return all non-deleted checklists for an event."""
        ...

    @abstractmethod
    def list_pending_overdue(self, as_of_date: date) -> list[Checklist]:
        """Return PENDING checklists whose due_date < as_of_date.

        Used by the background overdue detection worker.
        Excludes soft-deleted records.
        """
        ...

    @abstractmethod
    def save(self, checklist: Checklist) -> Checklist: ...

    @abstractmethod
    def delete(self, checklist_id: uuid.UUID) -> None:
        """Hard-delete a checklist (used only for actual removal)."""
        ...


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
