"""Repository port for ProcessingRun.

Infrastructure implements this interface.  Application depends on the
port, never on the concrete repository.
"""

from __future__ import annotations

import uuid
from abc import ABC, abstractmethod

from .processing_run import ProcessingRun


class IProcessingRunRepository(ABC):
    """Abstract repository for ProcessingRun persistence."""

    @abstractmethod
    def get_by_id(self, run_id: uuid.UUID) -> ProcessingRun | None:
        """Return a processing run by ID, or None."""

    @abstractmethod
    def get_by_document(
        self, document_id: uuid.UUID
    ) -> list[ProcessingRun]:
        """Return all processing runs for a document, ordered by created_at desc."""

    @abstractmethod
    def get_by_document_and_type(
        self, document_id: uuid.UUID, run_type: str
    ) -> list[ProcessingRun]:
        """Return processing runs for a document filtered by type."""

    @abstractmethod
    def get_by_document_and_run_id(
        self, document_id: uuid.UUID, run_id: uuid.UUID
    ) -> ProcessingRun | None:
        """Return a specific processing run for a document."""

    @abstractmethod
    def save(self, run: ProcessingRun) -> ProcessingRun:
        """Persist a processing run (create or update)."""

    @abstractmethod
    def exists_completed_for_document(
        self, document_id: uuid.UUID, run_id: uuid.UUID
    ) -> bool:
        """Return True if this specific run is already completed."""
