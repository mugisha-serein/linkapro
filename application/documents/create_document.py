"""CreateDocument command and handler — Application boundary for document creation.

This handler enforces authorization, delegates hashing and storage to
ports, creates the domain entity, and persists via the repository port.
It does NOT import any concrete Infrastructure class.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import IO

from domain.documents.document import Document
from domain.documents.errors import DocumentAuthorizationError, DocumentValidationError

from .dtos import DocumentDTO


@dataclass(frozen=True)
class CreateDocumentCommand:
    """Command to upload and register a new document.

    The actor_id is the user performing the upload.  The owner_id is
    the business/vendor entity that will own the document.  Authorization
    logic verifies that actor_id is authorized to upload for owner_id.
    """

    actor_id: uuid.UUID
    owner_id: uuid.UUID
    document_type: str
    original_filename: str
    mime_type: str
    file_size: int
    file_obj: IO[bytes]


class CreateDocumentHandler:
    """Application handler for document creation.

    Dependencies are injected via the constructor.  All dependencies
    are ports (abstract interfaces), never concrete implementations.
    """

    def __init__(
        self,
        document_repo,
        hash_service,
        storage_service,
        event_dispatcher=None,
    ) -> None:
        self._document_repo = document_repo
        self._hash_service = hash_service
        self._storage_service = storage_service
        self._event_dispatcher = event_dispatcher

    def handle(self, cmd: CreateDocumentCommand) -> DocumentDTO:
        """Execute the create-document use case.

        Steps:
            1. Validate authorization (actor → owner).
            2. Compute SHA-256 from original bytes.
            3. Check for duplicate hash (same owner, same file).
            4. Store file via storage port.
            5. Create domain entity.
            6. Persist via repository port.
            7. Emit domain event (if consumer exists).
        """
        # 1. Authorization
        self._authorize(cmd.actor_id, cmd.owner_id)

        # 2. Compute SHA-256
        sha256_hex = self._hash_service.compute_sha256(cmd.file_obj)

        # 3. Duplicate check
        if self._document_repo.exists_by_hash(cmd.owner_id, sha256_hex):
            raise DocumentValidationError(
                "A document with identical content already exists for this business."
            )

        # 4. Store file
        folder = f"verification_documents/{cmd.owner_id}"
        storage_ref = self._storage_service.store(
            cmd.file_obj, folder=folder, filename=cmd.original_filename
        )

        # 5. Create domain entity
        from domain.documents.hash_value import SHA256Hash

        document = Document(
            id=uuid.uuid4(),
            owner_id=cmd.owner_id,
            document_type=cmd.document_type,
            original_filename=cmd.original_filename,
            mime_type=cmd.mime_type,
            file_size=cmd.file_size,
            storage_reference=storage_ref,
            sha256=SHA256Hash(sha256_hex),
        )

        # 6. Persist
        saved = self._document_repo.save(document)

        # 7. Emit event (no confirmed durable consumer — keep internal)
        if self._event_dispatcher is not None:
            from domain.documents.document_events import DocumentUploaded

            event = DocumentUploaded(
                document_id=saved.id,
                owner_id=saved.owner_id,
                document_type=saved.document_type,
                sha256=saved.sha256.value,
                occurred_at=saved.created_at,
            )
            self._event_dispatcher.dispatch(event)

        return DocumentDTO.from_domain(saved)

    @staticmethod
    def _authorize(actor_id: uuid.UUID, owner_id: uuid.UUID) -> None:
        """Verify the actor is authorized to upload for the owner.

        For this increment, owner_id == actor_id is the simplest safe
        rule.  Later increments will add proper vendor-role authorization.
        """
        if actor_id != owner_id:
            raise DocumentAuthorizationError(
                "You are not authorized to upload documents for this business."
            )

    @staticmethod
    def _to_dto(document: Document) -> DocumentDTO:
        return DocumentDTO.from_domain(document)
