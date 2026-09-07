"""Document aggregate — canonical domain entity for the Documents bounded context.

This entity represents a document artifact and its lifecycle.  It does NOT
represent OCR text, extraction evidence, validation findings, or official
verification results.  Those belong to later increments.

Immutable by convention (except lifecycle status):
    - id
    - owner_id (business/vendor reference)
    - document_type
    - original_filename
    - mime_type
    - file_size
    - storage_reference
    - sha256
    - created_at

Processing tracking (set during processing lifecycle):
    - processing_job_id — unique identifier for a processing attempt
    - processing_started_at — timestamp when processing began
    - extracted_at — timestamp when processing completed successfully

Enforcement: the repository creates new documents rather than mutating
identity fields.  Lifecycle methods are the only sanctioned mutation
path for status-related fields.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime

from domain.shared.utils import utc_now

from .document_status import DocumentStatus, is_valid_transition
from .document_type import DocumentType
from .errors import DocumentValidationError, InvalidDocumentTransition
from .hash_value import SHA256Hash


@dataclass
class Document:
    """Document aggregate root.

    Lifecycle transitions MUST go through the explicit domain methods:
        document.queue()
        document.start_processing(job_id)
        document.mark_extracted()
        document.mark_failed(reason)

    Direct ``document.status = ...`` is forbidden.
    """

    id: uuid.UUID
    owner_id: uuid.UUID
    document_type: DocumentType
    original_filename: str
    mime_type: str
    file_size: int
    storage_reference: str
    sha256: SHA256Hash
    status: DocumentStatus = DocumentStatus.UPLOADED
    failure_reason: str | None = None
    processing_job_id: uuid.UUID | None = None
    processing_started_at: datetime | None = None
    extracted_at: datetime | None = None
    current_processing_run_id: uuid.UUID | None = None
    created_at: datetime = field(default_factory=utc_now)
    updated_at: datetime = field(default_factory=utc_now)

    def __post_init__(self) -> None:
        # Coerce string enums to proper enum types
        if isinstance(self.document_type, str):
            object.__setattr__(self, "document_type", DocumentType(self.document_type))
        if isinstance(self.status, str):
            object.__setattr__(self, "status", DocumentStatus(self.status))
        # Validate immutable fields
        self._validate()

    # ── Immutable field validation ─────────────────────────────────
    def _validate(self) -> None:
        if not self.original_filename:
            raise DocumentValidationError("original_filename must not be empty")
        if not self.mime_type:
            raise DocumentValidationError("mime_type must not be empty")
        if self.file_size <= 0:
            raise DocumentValidationError("file_size must be positive")
        if not self.storage_reference:
            raise DocumentValidationError("storage_reference must not be empty")
        if not isinstance(self.sha256, SHA256Hash):
            raise DocumentValidationError("sha256 must be a SHA256Hash instance")

    # ── Lifecycle state machine ────────────────────────────────────
    def queue(self) -> None:
        """Transition UPLOADED → QUEUED."""
        self._transition_to(DocumentStatus.QUEUED)

    def start_processing(self, job_id: uuid.UUID | None = None) -> None:
        """Transition QUEUED → PROCESSING.

        Args:
            job_id: Optional processing job identifier for tracking.
                    If provided, it is stored on the document for
                    idempotency and diagnostic purposes.
        """
        self._transition_to(DocumentStatus.PROCESSING)
        object.__setattr__(self, "processing_started_at", utc_now())
        if job_id is not None:
            object.__setattr__(self, "processing_job_id", job_id)

    def mark_extracted(self) -> None:
        """Transition PROCESSING → EXTRACTED.

        This means processing infrastructure completed successfully:
        storage access verified, SHA-256 integrity confirmed, file
        readability validated.  The document is ready for OCR/extraction
        in a later increment.
        """
        self._transition_to(DocumentStatus.EXTRACTED)
        object.__setattr__(self, "extracted_at", utc_now())

    def mark_failed(self, reason: str) -> None:
        """Transition PROCESSING → FAILED."""
        if not reason:
            raise DocumentValidationError("failure_reason must not be empty")
        self._transition_to(DocumentStatus.FAILED)
        object.__setattr__(self, "failure_reason", reason)

    def _transition_to(self, target: DocumentStatus) -> None:
        """Guard and apply a status transition."""
        if not is_valid_transition(self.status, target):
            raise InvalidDocumentTransition(
                f"Cannot transition from {self.status.value!r} to {target.value!r}. "
                f"Allowed: {[s.value for s in self._allowed_from_current()]}"
            )
        object.__setattr__(self, "status", target)
        object.__setattr__(self, "updated_at", utc_now())

    def _allowed_from_current(self) -> set[DocumentStatus]:
        from .document_status import allowed_transitions

        return allowed_transitions(self.status)
