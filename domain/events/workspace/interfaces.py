"""Repository interfaces for the workspace aggregate."""

from abc import ABC, abstractmethod
from uuid import UUID

from domain.events.workspace.entity import (
    EventBudgetItem,
    EventDocument,
    EventQuestionAnswer,
    EventStage,
    EventTask,
    EventTimelineItem,
    EventVendorRequirement,
)


class StageRepository(ABC):
    """Abstract repository for workspace stage persistence."""

    @abstractmethod
    def get_by_id(self, stage_id: UUID) -> EventStage | None:
        """Return a stage by ID, or None."""

    @abstractmethod
    def list_by_event(self, event_id: UUID) -> list[EventStage]:
        """Return all stages for an event, ordered."""

    @abstractmethod
    def save(self, stage: EventStage) -> EventStage:
        """Persist a stage (create or update)."""

    @abstractmethod
    def delete(self, stage_id: UUID) -> None:
        """Hard-delete a stage and cascade children."""


class TaskRepository(ABC):
    """Abstract repository for workspace task persistence."""

    @abstractmethod
    def get_by_id(self, task_id: UUID) -> EventTask | None:
        """Return a task by ID, or None."""

    @abstractmethod
    def list_by_stage(self, stage_id: UUID) -> list[EventTask]:
        """Return all tasks for a stage, ordered."""

    @abstractmethod
    def list_by_event(self, event_id: UUID) -> list[EventTask]:
        """Return all tasks for an event."""

    @abstractmethod
    def save(self, task: EventTask) -> EventTask:
        """Persist a task (create or update)."""

    @abstractmethod
    def delete(self, task_id: UUID) -> None:
        """Hard-delete a task."""


class BudgetItemRepository(ABC):
    """Abstract repository for workspace budget item persistence."""

    @abstractmethod
    def get_by_id(self, item_id: UUID) -> EventBudgetItem | None:
        """Return a budget item by ID, or None."""

    @abstractmethod
    def list_by_stage(self, stage_id: UUID) -> list[EventBudgetItem]:
        """Return all budget items for a stage, ordered."""

    @abstractmethod
    def list_by_event(self, event_id: UUID) -> list[EventBudgetItem]:
        """Return all budget items for an event."""

    @abstractmethod
    def save(self, item: EventBudgetItem) -> EventBudgetItem:
        """Persist a budget item (create or update)."""

    @abstractmethod
    def delete(self, item_id: UUID) -> None:
        """Hard-delete a budget item."""


class VendorRequirementRepository(ABC):
    """Abstract repository for workspace vendor requirement persistence."""

    @abstractmethod
    def get_by_id(self, requirement_id: UUID) -> EventVendorRequirement | None:
        """Return a vendor requirement by ID, or None."""

    @abstractmethod
    def list_by_stage(self, stage_id: UUID) -> list[EventVendorRequirement]:
        """Return all vendor requirements for a stage, ordered."""

    @abstractmethod
    def list_by_event(self, event_id: UUID) -> list[EventVendorRequirement]:
        """Return all vendor requirements for an event."""

    @abstractmethod
    def save(self, requirement: EventVendorRequirement) -> EventVendorRequirement:
        """Persist a vendor requirement (create or update)."""

    @abstractmethod
    def delete(self, requirement_id: UUID) -> None:
        """Hard-delete a vendor requirement."""


class QuestionAnswerRepository(ABC):
    """Abstract repository for workspace question/answer persistence."""

    @abstractmethod
    def get_by_id(self, qa_id: UUID) -> EventQuestionAnswer | None:
        """Return a Q&A by ID, or None."""

    @abstractmethod
    def list_by_stage(self, stage_id: UUID) -> list[EventQuestionAnswer]:
        """Return all Q&As for a stage."""

    @abstractmethod
    def list_by_event(self, event_id: UUID) -> list[EventQuestionAnswer]:
        """Return all Q&As for an event, ordered."""

    @abstractmethod
    def save(self, qa: EventQuestionAnswer) -> EventQuestionAnswer:
        """Persist a Q&A (create or update)."""

    @abstractmethod
    def delete(self, qa_id: UUID) -> None:
        """Hard-delete a Q&A."""


class TimelineItemRepository(ABC):
    """Abstract repository for workspace timeline item persistence."""

    @abstractmethod
    def get_by_id(self, item_id: UUID) -> EventTimelineItem | None:
        """Return a timeline item by ID, or None."""

    @abstractmethod
    def list_by_event(self, event_id: UUID) -> list[EventTimelineItem]:
        """Return all timeline items for an event, ordered by scheduled_at."""

    @abstractmethod
    def save(self, item: EventTimelineItem) -> EventTimelineItem:
        """Persist a timeline item (create or update)."""

    @abstractmethod
    def delete(self, item_id: UUID) -> None:
        """Hard-delete a timeline item."""


class DocumentRepository(ABC):
    """Abstract repository for workspace document persistence."""

    @abstractmethod
    def get_by_id(self, doc_id: UUID) -> EventDocument | None:
        """Return a document by ID, or None."""

    @abstractmethod
    def list_by_event(self, event_id: UUID) -> list[EventDocument]:
        """Return all documents for an event."""

    @abstractmethod
    def save(self, doc: EventDocument) -> EventDocument:
        """Persist a document (create or update)."""

    @abstractmethod
    def delete(self, doc_id: UUID) -> None:
        """Hard-delete a document."""
