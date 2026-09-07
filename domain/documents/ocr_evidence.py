"""OCR evidence value objects — immutable provenance-preserving structures.

These represent the raw output of an OCR processing run.  They are
derived evidence, never canonical business truth.

Coordinate system:
    origin: top-left of the rendered page
    units: pixels (engine-specific; recorded in metadata)
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class BoundingBox:
    """Axis-aligned bounding box on a rendered page.

    Coordinates are in pixels from the top-left origin.
    """

    x: int
    y: int
    width: int
    height: int

    def __post_init__(self) -> None:
        if self.width < 0 or self.height < 0:
            raise ValueError("width and height must be non-negative")


@dataclass(frozen=True)
class OCRRegion:
    """A text region detected by the OCR engine.

    Preserves raw text, confidence, spatial location, and sequencing.
    """

    text: str
    confidence: float | None = None
    bounding_box: BoundingBox | None = None
    region_type: str = "block"  # block, line, word, paragraph
    sequence: int = 0


@dataclass(frozen=True)
class OCRPage:
    """One rendered page of OCR output.

    Contains the full-page text and individual regions.
    """

    page_number: int
    text: str
    width: int | None = None
    height: int | None = None
    regions: tuple[OCRRegion, ...] = ()
    confidence: float | None = None  # page-level confidence if provided


@dataclass(frozen=True)
class OCREvidence:
    """Complete OCR evidence for a processing run.

    This is the immutable evidence record.  Once created for a completed
    run, it must never be mutated.  To obtain different OCR output,
    create a NEW ProcessingRun.
    """

    processing_run_id: object  # uuid.UUID but avoids import at domain level
    document_id: object
    engine: str
    engine_version: str
    language: str
    pages: tuple[OCRPage, ...] = ()
    raw_text: str = ""  # full concatenated raw OCR text
    metadata: dict = field(default_factory=dict)
    warnings: tuple[str, ...] = ()
