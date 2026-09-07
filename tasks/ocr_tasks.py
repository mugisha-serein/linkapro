"""Celery task for OCR processing of canonical Documents.

This is a THIN execution wrapper.  All business logic is in
RunDocumentOCRHandler.
"""

from __future__ import annotations

import logging
import uuid

from celery import shared_task

logger = logging.getLogger(__name__)

# Transient failure codes that are safe to retry.
OCR_RETRYABLE_FAILURE_CODES = frozenset({
    "OCR_UNAVAILABLE",
    "OCR_TIMEOUT",
    "OCR_ENGINE_ERROR",
    "PDF_RENDER_ERROR",
})


@shared_task(
    bind=True,
    max_retries=3,
    retry_backoff=True,
    retry_jitter=True,
    retry_backoff_max=120,
    name="tasks.ocr_tasks.run_document_ocr_task",
)
def run_document_ocr_task(
    self,
    document_id: str,
    processing_run_id: str,
    language: str = "eng",
) -> dict:
    """Run OCR on a canonical Document.

    This is a THIN execution wrapper.  All business logic is in
    RunDocumentOCRHandler.

    Args:
        document_id: String UUID of the document to process.
        processing_run_id: String UUID of the ProcessingRun.
        language: OCR language code (default: "eng").

    Returns:
        A dict with the document status and processing outcome.
    """
    from interface.documents.document_services import get_run_document_ocr_handler

    logger.info(
        "OCR task started.",
        extra={
            "document_id": document_id,
            "processing_run_id": processing_run_id,
            "task_id": self.request.id,
        },
    )

    handler = get_run_document_ocr_handler()

    from application.documents.run_document_ocr import RunDocumentOCRCommand

    cmd = RunDocumentOCRCommand(
        document_id=uuid.UUID(document_id),
        processing_run_id=uuid.UUID(processing_run_id),
        language=language,
    )

    try:
        result_dto = handler.handle(cmd)
    except Exception as exc:
        logger.exception(
            "OCR task failed.",
            extra={
                "document_id": document_id,
                "processing_run_id": processing_run_id,
                "task_id": self.request.id,
            },
        )

        failure_code = _extract_ocr_failure_code(exc)
        if (
            failure_code in OCR_RETRYABLE_FAILURE_CODES
            and self.request.retries < self.max_retries
        ):
            raise self.retry(exc=exc)

        return {
            "status": "failed",
            "document_id": document_id,
            "processing_run_id": processing_run_id,
            "failure_code": failure_code or "OCR_ENGINE_ERROR",
        }

    logger.info(
        "OCR task completed.",
        extra={
            "document_id": document_id,
            "processing_run_id": processing_run_id,
            "task_id": self.request.id,
            "status": result_dto.status,
        },
    )

    return {
        "status": result_dto.status,
        "document_id": document_id,
        "processing_run_id": processing_run_id,
    }


def _extract_ocr_failure_code(exc: Exception) -> str | None:
    """Extract a failure code from an exception."""
    from domain.documents.errors import (
        DocumentIntegrityError,
        InvalidDocumentTransition,
    )

    if isinstance(exc, DocumentIntegrityError):
        return "DOCUMENT_INTEGRITY_MISMATCH"
    if isinstance(exc, InvalidDocumentTransition):
        return "OCR_ENGINE_ERROR"

    msg = str(exc).lower()
    from domain.documents.errors import (
        OCR_PERMANENT_FAILURE_CODES,
        OCR_RETRYABLE_FAILURE_CODES,
    )

    for code in (*OCR_RETRYABLE_FAILURE_CODES, *OCR_PERMANENT_FAILURE_CODES):
        if code.lower() in msg:
            return code
    return None
