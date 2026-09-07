"""ClassifyAndExtractRDB command and handler — Application boundary for RDB extraction.

This handler orchestrates:
    1. Load OCR evidence.
    2. Create ExtractionRun (PENDING → RUNNING).
    3. Invoke classifier → determine certificate family.
    4. Invoke family-specific extractor → produce candidate data.
    5. Persist candidate data + field evidence.
    6. Transition ExtractionRun to COMPLETED.

On failure:
    - ExtractionRun → FAILED

The handler owns orchestration.  Celery is a thin execution wrapper.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from typing import Protocol

from domain.documents.errors import DocumentNotFoundError
from domain.documents.processing_run import ProcessingRunStatus
from domain.documents.rdb_extraction import ExtractionRun, ExtractionRunStatus
from domain.shared.utils import utc_now

from .classify_rdb_certificate import (
    ClassificationResult,
    IRDBCertificateClassifierPort,
)
from .extract_rdb_fields import ExtractionResult, IRDBCertificateExtractorPort
from .dtos import DocumentDTO

logger = logging.getLogger(__name__)

SYSTEM_ACTOR_ID = uuid.UUID("00000000-0000-0000-0000-000000000000")


# ── Ports ──────────────────────────────────────────────────────────
class OCRLoadableEvidence:
    """Protocol for loading OCR evidence."""

    def load_for_processing_run(self, processing_run_id): ...


class ExtractionRunWriter(Protocol):
    def save(self, run: ExtractionRun) -> ExtractionRun: ...
    def get_by_document_and_run_id(self, document_id, run_id): ...
    def exists_completed_for_document(self, document_id, run_id) -> bool: ...


class CandidateWriter(Protocol):
    def save_candidate(
        self,
        extraction_run_id,
        document_id,
        processing_run_id,
        classification_result,
        extraction_result,
    ) -> None: ...


# ── Command ─────────────────────────────────────────────────────────
@dataclass(frozen=True)
class ClassifyAndExtractRDBCommand:
    """Command to classify and extract RDB certificate data."""

    document_id: uuid.UUID
    processing_run_id: uuid.UUID
    extraction_run_id: uuid.UUID
    actor_id: uuid.UUID = SYSTEM_ACTOR_ID


# ── Handler ─────────────────────────────────────────────────────────
class ClassifyAndExtractRDBHandler:
    """Application handler for RDB classification and extraction."""

    def __init__(
        self,
        document_repo,
        classifier_port: IRDBCertificateClassifierPort,
        extractor_port: IRDBCertificateExtractorPort,
        evidence_loader: OCRLoadableEvidence,
        extraction_run_writer: ExtractionRunWriter,
        candidate_writer: CandidateWriter,
    ) -> None:
        self._document_repo = document_repo
        self._classifier = classifier_port
        self._extractor = extractor_port
        self._evidence_loader = evidence_loader
        self._run_writer = extraction_run_writer
        self._candidate_writer = candidate_writer

    def handle(self, cmd: ClassifyAndExtractRDBCommand) -> dict:
        """Execute the classify-and-extract use case."""
        # 1. Load document
        document = self._document_repo.get_by_id(cmd.document_id)
        if document is None:
            raise DocumentNotFoundError(
                f"Document {cmd.document_id} not found."
            )

        # 2. Idempotency check
        if self._run_writer.exists_completed_for_document(
            cmd.document_id, cmd.extraction_run_id
        ):
            return {"status": "completed", "document_id": str(cmd.document_id)}

        # 3. Create or load ExtractionRun
        extraction_run = self._run_writer.get_by_document_and_run_id(
            cmd.document_id, cmd.extraction_run_id
        )
        if extraction_run is None:
            extraction_run = ExtractionRun(
                id=cmd.extraction_run_id,
                document_id=cmd.document_id,
                processing_run_id=cmd.processing_run_id,
                extractor_name="rdb_v1",
                extractor_version="1.0.0",
            )
        elif extraction_run.status == ExtractionRunStatus.RUNNING:
            return {"status": "running", "document_id": str(cmd.document_id)}
        elif extraction_run.status == ExtractionRunStatus.FAILED:
            return {"status": "failed", "document_id": str(cmd.document_id)}

        # 4. Transition to RUNNING
        if extraction_run.status == ExtractionRunStatus.PENDING:
            extraction_run.start()
            self._run_writer.save(extraction_run)

        # 5. Load OCR evidence
        try:
            evidence_data = self._evidence_loader.load_for_processing_run(
                cmd.processing_run_id
            )
        except Exception as exc:
            self._fail_run(
                extraction_run,
                "EVIDENCE_LOAD_ERROR",
                str(exc),
            )
            raise

        ocr_text = evidence_data.get("raw_text", "")
        pages = evidence_data.get("pages", [])

        # 6. Classify certificate family
        try:
            classification = self._classifier.classify(ocr_text, pages)
        except Exception as exc:
            self._fail_run(
                extraction_run,
                "CLASSIFICATION_ERROR",
                str(exc),
            )
            raise

        extraction_run.certificate_family = classification.family
        extraction_run.classification_confidence = classification.confidence

        # 7. If unclassified, still persist but mark low confidence
        if classification.family is None:
            extraction_run.complete()
            self._run_writer.save(extraction_run)
            self._candidate_writer.save_candidate(
                extraction_run_id=extraction_run.id,
                document_id=cmd.document_id,
                processing_run_id=cmd.processing_run_id,
                classification_result=classification,
                extraction_result=None,
            )
            return {
                "status": "completed",
                "document_id": str(cmd.document_id),
                "certificate_family": None,
            }

        # 8. Extract fields
        try:
            extraction = self._extractor.extract(
                ocr_text, pages, classification.family
            )
        except Exception as exc:
            self._fail_run(
                extraction_run,
                "EXTRACTION_ERROR",
                str(exc),
            )
            raise

        # 9. Persist candidate data + evidence
        try:
            self._candidate_writer.save_candidate(
                extraction_run_id=extraction_run.id,
                document_id=cmd.document_id,
                processing_run_id=cmd.processing_run_id,
                classification_result=classification,
                extraction_result=extraction,
            )
        except Exception as exc:
            self._fail_run(
                extraction_run,
                "CANDIDATE_PERSISTENCE_ERROR",
                str(exc),
            )
            raise

        # 10. Complete extraction run
        extraction_run.complete()
        self._run_writer.save(extraction_run)

        return {
            "status": "completed",
            "document_id": str(cmd.document_id),
            "certificate_family": classification.family.value
            if classification.family
            else None,
        }

    def _fail_run(
        self,
        extraction_run: ExtractionRun,
        error_code: str,
        error_message: str,
    ) -> None:
        try:
            if extraction_run.status == ExtractionRunStatus.RUNNING:
                extraction_run.fail(error_code, error_message)
                self._run_writer.save(extraction_run)
        except Exception:
            logger.exception(
                "Failed to mark ExtractionRun as FAILED.",
                extra={"run_id": str(extraction_run.id)},
            )
