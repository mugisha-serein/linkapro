"""Repository interface for EventVendorAssignment."""

import uuid
from abc import ABC, abstractmethod

from domain.events.event.vendor_assignment import EventVendorAssignment


class IVendorAssignmentRepository(ABC):
    @abstractmethod
    def get_by_id(self, assignment_id: uuid.UUID) -> EventVendorAssignment | None:
        """Return an assignment by ID, or None."""

    @abstractmethod
    def get_by_event_and_vendor(
        self, event_id: uuid.UUID, vendor_id: uuid.UUID
    ) -> EventVendorAssignment | None:
        """Return the assignment for a specific event and vendor, or None."""

    @abstractmethod
    def list_by_event(self, event_id: uuid.UUID) -> list[EventVendorAssignment]:
        """Return all assignments for an event, ordered by created_at desc."""

    @abstractmethod
    def count_distinct_vendors_by_planner(self, planner_id: uuid.UUID) -> int:
        """Return the count of distinct vendors assigned to events owned by the planner."""

    @abstractmethod
    def count_by_events(self, event_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
        """Batch-count vendor assignments for a list of event IDs.

        Returns a dict mapping event_id → vendor count.
        Events with no assignments are omitted (default to 0 by the caller).
        """

    @abstractmethod
    def save(self, assignment: EventVendorAssignment) -> EventVendorAssignment:
        """Persist an assignment (create or update)."""

    @abstractmethod
    def delete(self, assignment_id: uuid.UUID) -> None:
        """Hard-delete an assignment."""
