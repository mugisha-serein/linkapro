"""Document processing adapter — infrastructure implementation of DocumentProcessingPort.

Performs foundation processing work:
    1. Retrieve file from storage
    2. Compute SHA-256 of retrieved bytes
    3. Compare with expected hash
    4. Verify file readability

This is NOT OCR/extraction.  It verifies that the stored document is
accessible, intact, and readable — the foundation that the OCR pipeline
will build upon.
"""

from __future__ import annotations

import hashlib
import logging
from io import BytesIO
from typing import IO

from application.documents.process_document import ProcessingResult
from domain.documents.storage_port import IDocumentStorage

logger = logging.getLogger(__name__)

# Read in 64 KB chunks to avoid loading large files entirely into memory.
_CHUNK_SIZE = 65_536


class DocumentProcessingAdapter:
    """Infrastructure adapter for document processing verification.

    Dependencies are injected — no concrete instantiation of services.
    """

    def __init__(self, storage: IDocumentStorage) -> None:
        self._storage = storage

    def process(
        self,
        storage_reference: str,
        expected_sha256: str,
    ) -> ProcessingResult:
        """Process a document: verify storage access, integrity, readability.

        Args:
            storage_reference: Opaque storage reference for the document.
            expected_sha256: The expected SHA-256 hex digest (lowercase).

        Returns:
            A ProcessingResult indicating the outcome of each check.
        """
        # 1. Storage access verification
        try:
            file_obj: IO[bytes] = self._storage.retrieve(storage_reference)
        except FileNotFoundError:
            logger.warning(
                "Document not found in storage.",
                extra={"storage_reference": storage_reference},
            )
            return ProcessingResult(
                storage_access=False,
                integrity_check=False,
                file_readable=False,
                failure_code="STORAGE_UNAVAILABLE",
            )
        except Exception as exc:
            logger.warning(
                "Failed to retrieve document from storage.",
                extra={"storage_reference": storage_reference},
                exc_info=exc,
            )
            return ProcessingResult(
                storage_access=False,
                integrity_check=False,
                file_readable=False,
                failure_code="STORAGE_UNAVAILABLE",
            )

        # 2. File readability verification + SHA-256 re-verification
        try:
            content = file_obj.read()
            if not content:
                return ProcessingResult(
                    storage_access=True,
                    integrity_check=False,
                    file_readable=False,
                    failure_code="DOCUMENT_READ_FAILURE",
                )

            recomputed = hashlib.sha256(content).hexdigest()

            if recomputed != expected_sha256.lower():
                logger.warning(
                    "Document integrity mismatch.",
                    extra={
                        "storage_reference": storage_reference,
                        "expected": expected_sha256,
                        "actual": recomputed,
                    },
                )
                return ProcessingResult(
                    storage_access=True,
                    integrity_check=False,
                    file_readable=True,
                    failure_code="DOCUMENT_INTEGRITY_MISMATCH",
                )

            return ProcessingResult(
                storage_access=True,
                integrity_check=True,
                file_readable=True,
            )

        except Exception as exc:
            logger.warning(
                "Failed to read/compute hash for document.",
                extra={"storage_reference": storage_reference},
                exc_info=exc,
            )
            return ProcessingResult(
                storage_access=True,
                integrity_check=False,
                file_readable=False,
                failure_code="DOCUMENT_READ_FAILURE",
            )
