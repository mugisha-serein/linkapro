"""OCR port — abstract interface for OCR extraction.

Infrastructure implements this with Tesseract or any other OCR engine.
The Application layer depends on this port, never on the concrete adapter.

The port receives a file-like object (bytes) and returns a structured
OCRResult.  It does NOT return Django models, ORM QuerySets, or HTTP
responses.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import IO


@dataclass(frozen=True)
class OCRPageResult:
    """OCR result for a single page."""

    page_number: int
    text: str
    width: int | None = None
    height: int | None = None
    confidence: float | None = None
    regions: tuple[OCRRegionResult, ...] = ()


@dataclass(frozen=True)
class OCRRegionResult:
    """OCR result for a text region within a page."""

    text: str
    confidence: float | None = None
    bbox: tuple[int, int, int, int] | None = None  # (x, y, w, h)
    region_type: str = "block"
    sequence: int = 0


@dataclass(frozen=True)
class OCRResult:
    """Structured result from the OCR engine.

    Framework-neutral — no Django, no ORM, no HTTP.
    """

    engine: str
    engine_version: str
    language: str
    pages: tuple[OCRPageResult, ...] = ()
    raw_text: str = ""
    metadata: dict = field(default_factory=dict)
    warnings: tuple[str, ...] = ()


class IOCRPort(ABC):
    """Abstract port for OCR extraction.

    Infrastructure implements this with the actual OCR engine.
    The Application depends on this port.
    """

    @abstractmethod
    def extract(
        self,
        file_obj: IO[bytes],
        mime_type: str,
        language: str = "eng",
    ) -> OCRResult:
        """Extract text from a document.

        Args:
            file_obj: A file-like object opened in binary mode.
                      Must be seekable.
            mime_type: MIME type of the document (e.g. "application/pdf").
            language: OCR language code (e.g. "eng", "fra", "kin").

        Returns:
            An OCRResult with extracted text, pages, and regions.

        Raises:
            OCREngineError: If the OCR engine fails.
            OCRTimeoutError: If OCR processing times out.
        """
        ...
