"""Domain events for the Document aggregate.

Increment 34 introduces DocumentUploaded as the foundation event.
Increment 35 adds processing lifecycle events.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime

from .document_type import DocumentType


@dataclass(frozen=True)
class DocumentUploaded:
    """Emitted when a new document is successfully created and stored.

    Producer:  Application command handler (CreateDocumentHandler).
    Payload:   document_id, owner_id, document_type, sha256, occurred_at.
    Consumer:  Future processing scheduler.
    Delivery:  INTERNAL (no confirmed durable consumer yet).
    """

    document_id: uuid.UUID
    owner_id: uuid.UUID
    document_type: DocumentType
    sha256: str
    occurred_at: datetime


@dataclass(frozen=True)
class DocumentQueued:
    """Emitted when a document enters the processing queue.

    Producer:  ProcessDocumentHandler (queue step).
    Payload:   document_id, processing_job_id, occurred_at.
    Consumer:  INTERNAL — processing pipeline orchestration event.
    Delivery:  INTERNAL.
    """

    document_id: uuid.UUID
    processing_job_id: uuid.UUID
    occurred_at: datetime


@dataclass(frozen=True)
class DocumentProcessingStarted:
    """Emitted when document processing begins.

    Producer:  ProcessDocumentHandler (processing step).
    Payload:   document_id, processing_job_id, occurred_at.
    Consumer:  INTERNAL.
    Delivery:  INTERNAL.
    """

    document_id: uuid.UUID
    processing_job_id: uuid.UUID
    occurred_at: datetime


@dataclass(frozen=True)
class DocumentProcessingCompleted:
    """Emitted when document processing completes successfully.

    Producer:  ProcessDocumentHandler (success path).
    Payload:   document_id, processing_job_id, occurred_at.
    Consumer:  INTERNAL.
    Delivery:  INTERNAL.
    """

    document_id: uuid.UUID
    processing_job_id: uuid.UUID
    occurred_at: datetime


@dataclass(frozen=True)
class DocumentProcessingFailed:
    """Emitted when document processing fails terminally.

    Producer:  ProcessDocumentHandler (failure path).
    Payload:   document_id, processing_job_id, failure_code, occurred_at.
    Consumer:  INTERNAL.
    Delivery:  INTERNAL.
    """

    document_id: uuid.UUID
    processing_job_id: uuid.UUID
    failure_code: str
    occurred_at: datetime


@dataclass(frozen=True)
class DocumentOCRStarted:
    """Emitted when OCR processing begins.

    Producer:  RunDocumentOCRHandler.
    Payload:   document_id, processing_run_id, occurred_at.
    Consumer:  INTERNAL.
    Delivery:  INTERNAL.
    """

    document_id: uuid.UUID
    processing_run_id: uuid.UUID
    occurred_at: datetime


@dataclass(frozen=True)
class DocumentOCRCompleted:
    """Emitted when OCR processing completes successfully.

    Producer:  RunDocumentOCRHandler.
    Payload:   document_id, processing_run_id, occurred_at.
    Consumer:  INTERNAL.
    Delivery:  INTERNAL.
    """

    document_id: uuid.UUID
    processing_run_id: uuid.UUID
    occurred_at: datetime


@dataclass(frozen=True)
class DocumentOCRFailed:
    """Emitted when OCR processing fails.

    Producer:  RunDocumentOCRHandler.
    Payload:   document_id, processing_run_id, failure_code, occurred_at.
    Consumer:  INTERNAL.
    Delivery:  INTERNAL.
    """

    document_id: uuid.UUID
    processing_run_id: uuid.UUID
    failure_code: str
    occurred_at: datetime
