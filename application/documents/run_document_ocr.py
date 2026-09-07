"""RunDocumentOCR command and handler — Application boundary for OCR extraction.

This handler orchestrates the OCR processing lifecycle:
    1. Load the canonical Document.
    2. Verify expected current state (QUEUED).
    3. Create a ProcessingRun (PENDING).
    4. Transition Document to PROCESSING.
    5. Persist both.
    6. Retrieve document from storage.
    7. Re-verify SHA-256 integrity.
    8. Invoke OCR port.
    9. Persist OCR evidence.
    10. Transition ProcessingRun to COMPLETED.
    11. Transition Document to EXTRACTED.

On failure:
    - ProcessingRun → FAILED
    - Document → FAILED (if not already)

The handler owns orchestration.  Celery is a thin execution wrapper.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from typing import IO, Protocol

from domain.documents.document import Document
from domain.documents.document_status import DocumentStatus
from domain.documents.errors import (
    DocumentAuthorizationError,
    DocumentIntegrityError,
    DocumentNotFoundError,
    InvalidDocumentTransition,
)
from domain.documents.ocr_port import IOCRPort, OCRResult
from domain.documents.processing_run import (
    ProcessingRun,
    ProcessingRunStatus,
    ProcessingRunType,
)
from domain.shared.utils import utc_now

from .dtos import DocumentDTO

logger = logging.getLogger(__name__)

# Well-known system actor for internal processing
SYSTEM_ACTOR_ID = uuid.UUID("00000000-0000-0000-0000-000000000000")


# ── Ports ──────────────────────────────────────────────────────────
class DocumentStorageReader(Protocol):
    """Port for retrieving document bytes for processing."""

    def retrieve(self, storage_reference: str) -> IO[bytes]: ...


class HashVerifier(Protocol):
    """Port for computing SHA-256 hashes."""

    def compute_sha256(self, file_obj: IO[bytes]) -> str: ...


class ProcessingRunWriter(Protocol):
    """Port for persisting processing runs."""

    def save(self, run: ProcessingRun) -> ProcessingRun: ...

    def get_by_document_and_run_id(
        self, document_id: uuid.UUID, run_id: uuid.UUID
    ) -> ProcessingRun | None: ...

    def exists_completed_for_document(
        self, document_id: uuid.UUID, run_id: uuid.UUID
    ) -> bool: ...


class EvidenceWriter(Protocol):
    """Port for persisting OCR evidence."""

    def save_evidence(
        self,
        run_id: uuid.UUID,
        document_id: uuid.UUID,
        ocr_result: OCRResult,
    ) -> None: ...


# ── Command ─────────────────────────────────────────────────────────
@dataclass(frozen=True)
class RunDocumentOCRCommand:
    """Command to run OCR on a canonical document.

    Args:
        document_id: The document to process.
        processing_run_id: Pre-created ProcessingRun ID (for idempotency).
        actor_id: System/internal actor.
        language: OCR language code.
    """

    document_id: uuid.UUID
    processing_run_id: uuid.UUID
    actor_id: uuid.UUID = SYSTEM_ACTOR_ID
    language: str = "eng"


# ── Handler ─────────────────────────────────────────────────────────
class RunDocumentOCRHandler:
    """Application handler for OCR processing.

    Dependencies are injected via the constructor.  All dependencies
    are ports (abstract interfaces), never concrete implementations.
    """

    def __init__(
        self,
        document_repo,
        ocr_port: IOCRPort,
        storage_reader: DocumentStorageReader,
        hash_verifier: HashVerifier,
        processing_run_writer: ProcessingRunWriter,
        evidence_writer: EvidenceWriter,
    ) -> None:
        self._document_repo = document_repo
        self._ocr_port = ocr_port
        self._storage_reader = storage_reader
        self._hash_verifier = hash_verifier
        self._run_writer = processing_run_writer
        self._evidence_writer = evidence_writer

    def handle(self, cmd: RunDocumentOCRCommand) -> DocumentDTO:
        """Execute the OCR processing use case.

        Transaction boundaries:
            TX #1: Create ProcessingRun (PENDING → RUNNING), transition
                   Document to PROCESSING.  COMMIT.
            OCR execution happens outside the transaction.
            TX #2: Persist OCR evidence, transition ProcessingRun to
                   COMPLETED, transition Document to EXTRACTED.  COMMIT.
        """
        # 1. Load document
        document = self._document_repo.get_by_id(cmd.document_id)
        if document is None:
            raise DocumentNotFoundError(
                f"Document {cmd.document_id} not found."
            )

        # 2. Verify expected state
        if document.status == DocumentStatus.EXTRACTED:
            # Idempotency: if this run is already completed, safe no-op
            if self._run_writer.exists_completed_for_document(
                cmd.document_id, cmd.processing_run_id
            ):
                return DocumentDTO.from_domain(document)
            # Document is extracted but this run isn't — unusual, proceed

        if document.status == DocumentStatus.FAILED:
            return DocumentDTO.from_domain(document)

        if document.status not in (
            DocumentStatus.QUEUED,
            DocumentStatus.PROCESSING,
        ):
            raise InvalidDocumentTransition(
                f"Cannot run OCR on document in state {document.status.value!r}."
            )

        # 3. Check idempotency — if run already completed, safe no-op
        if self._run_writer.exists_completed_for_document(
            cmd.document_id, cmd.processing_run_id
        ):
            return DocumentDTO.from_domain(document)

        # 4. Create or load ProcessingRun
        processing_run = self._run_writer.get_by_document_and_run_id(
            cmd.document_id, cmd.processing_run_id
        )
        if processing_run is None:
            processing_run = ProcessingRun(
                id=cmd.processing_run_id,
                document_id=cmd.document_id,
                run_type=ProcessingRunType.OCR,
                language=cmd.language,
            )
        elif processing_run.status == ProcessingRunStatus.RUNNING:
            # Another worker is already processing — safe no-op
            return DocumentDTO.from_domain(document)
        elif processing_run.status == ProcessingRunStatus.FAILED:
            # Terminal failure — safe no-op for this run
            return DocumentDTO.from_domain(document)

        # 5. Transition ProcessingRun to RUNNING
        if processing_run.status == ProcessingRunStatus.PENDING:
            processing_run.start()
            self._run_writer.save(processing_run)

        # 6. Transition Document to PROCESSING (if not already)
        if document.status == DocumentStatus.QUEUED:
            document.start_processing(job_id=cmd.processing_run_id)
            document.current_processing_run_id = cmd.processing_run_id
            self._document_repo.save(document)

        # 7. Retrieve document bytes
        try:
            file_obj = self._storage_reader.retrieve(
                document.storage_reference
            )
        except FileNotFoundError:
            self._fail_run_and_document(
                processing_run, document,
                "STORAGE_UNAVAILABLE",
                "Document not found in storage.",
            )
            raise
        except Exception as exc:
            self._fail_run_and_document(
                processing_run, document,
                "STORAGE_UNAVAILABLE",
                str(exc),
            )
            raise

        # 8. SHA-256 re-verification
        try:
            content = file_obj.read()
            recomputed = self._hash_verifier.compute_sha256(
                __import__("io").BytesIO(content)
            )
            if recomputed != document.sha256.value:
                self._fail_run_and_document(
                    processing_run, document,
                    "DOCUMENT_INTEGRITY_MISMATCH",
                    "SHA-256 hash mismatch during OCR processing.",
                )
                raise DocumentIntegrityError(
                    "Document integrity mismatch during OCR processing."
                )
        except DocumentIntegrityError:
            raise
        except Exception as exc:
            self._fail_run_and_document(
                processing_run, document,
                "DOCUMENT_READ_ERROR",
                str(exc),
            )
            raise

        # 9. Invoke OCR port
        try:
            from io import BytesIO

            ocr_result = self._ocr_port.extract(
                file_obj=BytesIO(content),
                mime_type=document.mime_type,
                language=cmd.language,
            )
        except Exception as exc:
            failure_code = _classify_ocr_error(exc)
            self._fail_run_and_document(
                processing_run, document,
                failure_code,
                str(exc),
            )
            if failure_code in ("OCR_UNAVAILABLE", "OCR_TIMEOUT", "OCR_ENGINE_ERROR"):
                raise  # Allow Celery retry for transient failures
            raise

        # 10. Persist OCR evidence
        try:
            self._evidence_writer.save_evidence(
                run_id=processing_run.id,
                document_id=document.id,
                ocr_result=ocr_result,
            )
        except Exception as exc:
            self._fail_run_and_document(
                processing_run, document,
                "OCR_RESULT_PERSISTENCE_ERROR",
                str(exc),
            )
            raise

        # 11. Transition ProcessingRun to COMPLETED
        processing_run.complete()
        self._run_writer.save(processing_run)

        # 12. Transition Document to EXTRACTED
        document.mark_extracted()
        document.current_processing_run_id = processing_run.id
        self._document_repo.save(document)

        return DocumentDTO.from_domain(document)

    def _fail_run_and_document(
        self,
        processing_run: ProcessingRun,
        document: Document,
        error_code: str,
        error_message: str,
    ) -> None:
        """Transition both ProcessingRun and Document to FAILED."""
        try:
            if processing_run.status == ProcessingRunStatus.RUNNING:
                processing_run.fail(error_code, error_message)
                self._run_writer.save(processing_run)
        except Exception:
            logger.exception(
                "Failed to mark ProcessingRun as FAILED.",
                extra={"run_id": str(processing_run.id)},
            )

        try:
            if document.status == DocumentStatus.PROCESSING:
                document.mark_failed(reason=error_code)
                self._document_repo.save(document)
        except Exception:
            logger.exception(
                "Failed to mark Document as FAILED.",
                extra={"document_id": str(document.id)},
            )


def _classify_ocr_error(exc: Exception) -> str:
    """Classify an OCR exception into a failure code."""
    exc_type = type(exc).__name__
    msg = str(exc).lower()

    if "timeout" in msg or exc_type == "OCRTimeoutError":
        return "OCR_TIMEOUT"
    if "unavailable" in msg or "not found" in msg:
        return "OCR_UNAVAILABLE"
    if "unsupported" in msg or "format" in msg:
        return "OCR_UNSUPPORTED_FORMAT"
    if "language" in msg:
        return "OCR_UNSUPPORTED_LANGUAGE"
    return "OCR_ENGINE_ERROR"
