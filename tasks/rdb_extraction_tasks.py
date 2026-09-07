"""Celery task for RDB certificate classification and extraction.

Thin wrapper around ClassifyAndExtractRDBHandler.
"""

from __future__ import annotations

import logging
import uuid

from celery import shared_task

logger = logging.getLogger(__name__)

OCR_RETRYABLE_FAILURE_CODES = frozenset({
    "CLASSIFICATION_ERROR",
    "EXTRACTION_ERROR",
})


@shared_task(
    bind=True,
    max_retries=2,
    retry_backoff=True,
    retry_jitter=True,
    retry_backoff_max=60,
    name="tasks.rdb_extraction_tasks.run_rdb_extraction_task",
)
def run_rdb_extraction_task(
    self,
    document_id: str,
    processing_run_id: str,
    extraction_run_id: str,
) -> dict:
    """Run RDB certificate classification and extraction.

    Args:
        document_id: String UUID of the document.
        processing_run_id: String UUID of the OCR ProcessingRun.
        extraction_run_id: String UUID of the ExtractionRun.

    Returns:
        A dict with status and identifiers.
    """
    from interface.documents.document_services import (
        get_classify_and_extract_rdb_handler,
    )

    logger.info(
        "RDB extraction task started.",
        extra={
            "document_id": document_id,
            "processing_run_id": processing_run_id,
            "extraction_run_id": extraction_run_id,
        },
    )

    handler = get_classify_and_extract_rdb_handler()

    from application.documents.classify_and_extract_rdb import (
        ClassifyAndExtractRDBCommand,
    )

    cmd = ClassifyAndExtractRDBCommand(
        document_id=uuid.UUID(document_id),
        processing_run_id=uuid.UUID(processing_run_id),
        extraction_run_id=uuid.UUID(extraction_run_id),
    )

    try:
        result = handler.handle(cmd)
    except Exception as exc:
        logger.exception(
            "RDB extraction task failed.",
            extra={
                "document_id": document_id,
                "extraction_run_id": extraction_run_id,
            },
        )
        failure_code = _extract_failure_code(exc)
        if (
            failure_code in OCR_RETRYABLE_FAILURE_CODES
            and self.request.retries < self.max_retries
        ):
            raise self.retry(exc=exc)
        return {
            "status": "failed",
            "document_id": document_id,
            "failure_code": failure_code or "EXTRACTION_ERROR",
        }

    logger.info(
        "RDB extraction task completed.",
        extra={
            "document_id": document_id,
            "extraction_run_id": extraction_run_id,
            "status": result.get("status"),
        },
    )
    return result


def _extract_failure_code(exc: Exception) -> str | None:
    msg = str(exc).lower()
    if "not found" in msg:
        return "EVIDENCE_LOAD_ERROR"
    if "classif" in msg:
        return "CLASSIFICATION_ERROR"
    if "extract" in msg:
        return "EXTRACTION_ERROR"
    return "EXTRACTION_ERROR"
