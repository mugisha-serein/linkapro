"""Celery task for RDB candidate validation.

Thin wrapper around ValidateRDRCandidateHandler.
"""

from __future__ import annotations

import logging
import uuid

from celery import shared_task

logger = logging.getLogger(__name__)


@shared_task(
    bind=True,
    max_retries=2,
    retry_backoff=True,
    retry_jitter=True,
    retry_backoff_max=60,
    name="tasks.rdb_validation_tasks.run_rdb_validation_task",
)
def run_rdb_validation_task(
    self,
    document_id: str,
    extraction_run_id: str,
    validation_run_id: str,
) -> dict:
    """Run RDB candidate validation.

    Args:
        document_id: String UUID of the document.
        extraction_run_id: String UUID of the ExtractionRun.
        validation_run_id: String UUID of the ValidationRun.

    Returns:
        A dict with status and validation result.
    """
    from interface.documents.document_services import (
        get_validate_rdb_candidate_handler,
    )

    logger.info(
        "RDB validation task started.",
        extra={
            "document_id": document_id,
            "extraction_run_id": extraction_run_id,
            "validation_run_id": validation_run_id,
        },
    )

    handler = get_validate_rdb_candidate_handler()

    from application.documents.validate_rdb_candidate import (
        ValidateRDRCandidateCommand,
    )

    cmd = ValidateRDRCandidateCommand(
        document_id=uuid.UUID(document_id),
        extraction_run_id=uuid.UUID(extraction_run_id),
        validation_run_id=uuid.UUID(validation_run_id),
    )

    try:
        result = handler.handle(cmd)
    except Exception as exc:
        logger.exception(
            "RDB validation task failed.",
            extra={
                "document_id": document_id,
                "validation_run_id": validation_run_id,
            },
        )
        failure_code = _extract_failure_code(exc)
        # Only retry transient failures
        if failure_code in ("CANDIDATE_LOAD_ERROR",) and self.request.retries < self.max_retries:
            raise self.retry(exc=exc)
        return {
            "status": "failed",
            "document_id": document_id,
            "failure_code": failure_code or "VALIDATION_ERROR",
        }

    logger.info(
        "RDB validation task completed.",
        extra={
            "document_id": document_id,
            "validation_run_id": validation_run_id,
            "status": result.get("status"),
            "validation_result": result.get("validation_result"),
        },
    )
    return result


def _extract_failure_code(exc: Exception) -> str:
    msg = str(exc).lower()
    if "not found" in msg:
        return "CANDIDATE_LOAD_ERROR"
    return "VALIDATION_ERROR"
