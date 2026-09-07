"""Celery tasks for the canonical Document processing pipeline.

This module contains the thin Celery wrapper that delegates ALL
business logic to the Application handler.  Celery is responsible
only for:
    - Receiving the document_id (string identifier only)
    - Scheduling retries for transient failures
    - Providing execution context (task ID, retry count)

Business rules, state transitions, and domain logic are NOT placed
inside tasks.  The ProcessDocumentHandler owns the lifecycle.
"""

from __future__ import annotations

import logging
import uuid

from celery import shared_task

logger = logging.getLogger(__name__)


# Transient failure codes that are safe to retry.
# Permanent/technical failures should NOT be retried.
RETRYABLE_FAILURE_CODES = frozenset({
    "STORAGE_UNAVAILABLE",
})


@shared_task(
    bind=True,
    max_retries=3,
    retry_backoff=True,
    retry_jitter=True,
    retry_backoff_max=60,
    name="tasks.canonical_document_tasks.process_document_task",
)
def process_document_task(self, document_id: str) -> dict:
    """Process a canonical Document through the processing pipeline.

    This is a THIN execution wrapper.  All business logic is in
    ProcessDocumentHandler.

    Args:
        document_id: String UUID of the document to process.

    Returns:
        A dict with the document status and processing outcome.
    """
    from interface.documents.document_services import get_process_document_handler

    logger.info(
        "Processing document task started.",
        extra={"document_id": document_id, "task_id": self.request.id},
    )

    handler = get_process_document_handler()

    from application.documents.process_document import ProcessDocumentCommand

    cmd = ProcessDocumentCommand(
        document_id=uuid.UUID(document_id),
        # The system actor — this task is only dispatched through the
        # Application-layer upload flow after a successful document creation.
        actor_id=uuid.UUID("00000000-0000-0000-0000-000000000000"),
    )

    try:
        result_dto = handler.handle(cmd)
    except Exception as exc:
        logger.exception(
            "Document processing task failed.",
            extra={"document_id": document_id, "task_id": self.request.id},
        )
        # Check if this is a transient failure worth retrying
        failure_code = _extract_failure_code(exc)
        if (
            failure_code in RETRYABLE_FAILURE_CODES
            and self.request.retries < self.max_retries
        ):
            raise self.retry(exc=exc)

        # Permanent failure — do not retry
        return {
            "status": "failed",
            "document_id": document_id,
            "failure_code": failure_code or "PROCESSING_EXCEPTION",
        }

    logger.info(
        "Processing document task completed.",
        extra={
            "document_id": document_id,
            "task_id": self.request.id,
            "status": result_dto.status,
        },
    )

    return {
        "status": result_dto.status,
        "document_id": document_id,
    }


def _extract_failure_code(exc: Exception) -> str | None:
    """Extract a failure code from an exception message if present."""
    from domain.documents.errors import (
        DocumentIntegrityError,
        InvalidDocumentTransition,
    )

    if isinstance(exc, DocumentIntegrityError):
        return "DOCUMENT_INTEGRITY_MISMATCH"
    if isinstance(exc, InvalidDocumentTransition):
        return "PROCESSING_EXCEPTION"
    # For other exceptions, try to match known failure codes in the message
    msg = str(exc)
    from domain.documents.errors import PROCESSING_FAILURE_CODES

    for code in PROCESSING_FAILURE_CODES:
        if code in msg:
            return code
    return None
