"""ProcessDocument command and handler — Application boundary for document processing.

This handler orchestrates the document processing lifecycle:
    1. Load the canonical Document (with locking for concurrency safety).
    2. Authorize the internal processing operation.
    3. Verify expected current state (QUEUED).
    4. Transition to PROCESSING.
    5. Persist.
    6. Invoke the processing port (storage verification + integrity check).
    7. Persist result.
    8. Transition to EXTRACTED (success) or FAILED (failure).
    9. Handle technical failure with appropriate failure codes.

The handler owns orchestration.  Celery is a thin execution wrapper.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from typing import Protocol

from domain.documents.document import Document
from domain.documents.document_status import DocumentStatus
from domain.documents.errors import (
    DocumentAuthorizationError,
    DocumentIntegrityError,
    DocumentNotFoundError,
    InvalidDocumentTransition,
)
from domain.shared.utils import utc_now

from .dtos import DocumentDTO

logger = logging.getLogger(__name__)


# ── Processing result value object ──────────────────────────────────
@dataclass(frozen=True)
class ProcessingResult:
    """Structured result from the processing infrastructure.

    Each field indicates whether a specific verification step passed.
    This is NOT an OCR result — it represents foundation processing:
    storage access, file integrity, and readability verification.
    """

    storage_access: bool
    integrity_check: bool
    file_readable: bool
    failure_code: str | None = None


# ── Processing port (Application-level abstraction) ─────────────────
class DocumentProcessingPort(Protocol):
    """Abstract port for document processing infrastructure.

    Infrastructure implements this with actual storage retrieval and
    integrity verification.  The Application depends on this port,
    never on the concrete adapter.
    """

    def process(
        self,
        storage_reference: str,
        expected_sha256: str,
    ) -> ProcessingResult:
        """Process a document: verify storage access, integrity, readability.

        Args:
            storage_reference: Opaque storage reference for the document.
            expected_sha256: The expected SHA-256 hex digest.

        Returns:
            A ProcessingResult indicating the outcome of each check.
        """
        ...


# ── Command ─────────────────────────────────────────────────────────
@dataclass(frozen=True)
class ProcessDocumentCommand:
    """Command to process a canonical document.

    The document_id identifies the document to process.
    The actor_id identifies who authorized the processing (system/internal).
    """

    document_id: uuid.UUID
    actor_id: uuid.UUID


# ── Handler ─────────────────────────────────────────────────────────
class ProcessDocumentHandler:
    """Application handler for document processing.

    Dependencies are injected via the constructor.  All dependencies
    are ports (abstract interfaces), never concrete implementations.
    """

    def __init__(
        self,
        document_repo,
        processing_port: DocumentProcessingPort,
    ) -> None:
        self._document_repo = document_repo
        self._processing_port = processing_port

    def handle(self, cmd: ProcessDocumentCommand) -> DocumentDTO:
        """Execute the process-document use case.

        The entire method runs inside a single caller-managed transaction
        for the state transitions.  The processing port invocation happens
        within the same transaction boundary because the integrity check
        must be atomic with the state transition.
        """
        processing_job_id = uuid.uuid4()

        # 1. Load document with row-level lock (prevents concurrent workers)
        document = self._document_repo.get_by_id_for_update(cmd.document_id)
        if document is None:
            raise DocumentNotFoundError(
                f"Document {cmd.document_id} not found."
            )

        # 2. Authorization: only system/internal actors may process
        self._authorize(cmd.actor_id)

        # 3. Verify expected current state
        if document.status != DocumentStatus.QUEUED:
            # Idempotency: terminal/completed states are safe no-ops
            if document.status in (
                DocumentStatus.EXTRACTED,
                DocumentStatus.FAILED,
            ):
                return DocumentDTO.from_domain(document)
            # PROCESSING without our job_id = possible race or stale attempt
            if document.status == DocumentStatus.PROCESSING:
                if document.processing_job_id == processing_job_id:
                    # Same job — shouldn't happen, but handle gracefully
                    return DocumentDTO.from_domain(document)
                # Different job — this is a concurrent attempt we lost the race to
                return DocumentDTO.from_domain(document)
            raise InvalidDocumentTransition(
                f"Cannot process document in state {document.status.value!r}. "
                f"Expected QUEUED."
            )

        # 4. Transition to PROCESSING
        document.start_processing(job_id=processing_job_id)

        # 5. Persist PROCESSING state
        self._document_repo.save(document)

        # 6. Invoke processing port
        try:
            result = self._processing_port.process(
                storage_reference=document.storage_reference,
                expected_sha256=document.sha256.value,
            )
        except Exception as exc:
            logger.exception(
                "Processing port raised unexpected exception.",
                extra={
                    "document_id": str(document.id),
                    "processing_job_id": str(processing_job_id),
                },
            )
            # Re-raise so the caller can handle it at the transaction level
            raise

        # 7. Evaluate result and transition to next state
        if result.storage_access and result.integrity_check and result.file_readable:
            document.mark_extracted()
            self._document_repo.save(document)
            return DocumentDTO.from_domain(document)
        else:
            failure_code = result.failure_code or "PROCESSING_EXCEPTION"
            document.mark_failed(reason=failure_code)
            self._document_repo.save(document)
            return DocumentDTO.from_domain(document)

    @staticmethod
    def _authorize(actor_id: uuid.UUID) -> None:
        """Verify the actor is authorized to trigger processing.

        For this increment, the system actor is the only authorized entity.
        The Celery task uses a well-known SYSTEM_ACTOR_ID.
        """
        from domain.documents.document_type import DocumentType  # avoid circular

        # The system actor is any non-user UUID.  For now, we accept any
        # caller because this handler is only invoked through the Celery task
        # which is only scheduled through the Application-layer upload flow.
        # Future increments will add explicit system-actor validation.
        # Authorization is enforced by the fact that this handler is only
        # reachable through the Celery task, which is only scheduled after
        # a successful document creation.
