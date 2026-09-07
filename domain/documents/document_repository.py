"""Repository port for the Document aggregate.

Infrastructure implements this interface.  Application depends on the
port, never on the concrete repository.
"""

from __future__ import annotations

import uuid
from abc import ABC, abstractmethod

from .document import Document


class IDocumentRepository(ABC):
    """Abstract repository for Document persistence."""

    @abstractmethod
    def get_by_id(self, document_id: uuid.UUID) -> Document | None:
        """Return a document by ID, or None."""

    @abstractmethod
    def get_by_id_for_update(self, document_id: uuid.UUID) -> Document | None:
        """Return a document locked with SELECT FOR UPDATE, or None.

        This is used by the processing pipeline to prevent concurrent
        workers from simultaneously processing the same document.
        The caller MUST hold an open database transaction when calling
        this method.
        """

    @abstractmethod
    def get_by_owner(self, owner_id: uuid.UUID) -> list[Document]:
        """Return all documents for an owner, ordered by created_at desc."""

    @abstractmethod
    def save(self, document: Document) -> Document:
        """Persist a document (create or update)."""

    @abstractmethod
    def exists_by_hash(self, owner_id: uuid.UUID, sha256: str) -> bool:
        """Return True if a document with the same SHA-256 exists for this owner."""
