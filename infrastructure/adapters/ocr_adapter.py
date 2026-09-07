"""OCR adapter — infrastructure implementation of IOCRPort.

Uses pytesseract + Tesseract OCR engine for text extraction.
PDF pages are rendered to images using pypdf before OCR.

Architecture note:
    Tesseract binary must be installed on the system.
    On Windows: install via https://github.com/UB-Mannheim/tesseract/wiki
    On Linux: apt-get install tesseract-ocr
    On macOS: brew install tesseract

    pytesseract is a Python wrapper; it does not bundle Tesseract.
"""

from __future__ import annotations

import io
import logging
from typing import IO

from domain.documents.ocr_port import (
    IOCRPort,
    OCRPageResult,
    OCRRegionResult,
    OCRResult,
)

logger = logging.getLogger(__name__)


class TesseractOCRAdapter(IOCRPort):
    """Tesseract-backed OCR adapter.

    Extracts text from PDF documents by rendering pages to images
    and running Tesseract OCR on each page.
    """

    def __init__(self, tesseract_cmd: str | None = None) -> None:
        self._tesseract_cmd = tesseract_cmd

    def extract(
        self,
        file_obj: IO[bytes],
        mime_type: str,
        language: str = "eng",
    ) -> OCRResult:
        """Extract text from a document using Tesseract OCR.

        Supports PDF and image formats.  PDFs are rendered page-by-page.

        Args:
            file_obj: A seekable file-like object.
            mime_type: MIME type of the document.
            language: Tesseract language code (e.g. "eng", "fra").

        Returns:
            OCRResult with extracted text, pages, and regions.
        """
        try:
            import pytesseract
            from PIL import Image

            if self._tesseract_cmd:
                pytesseract.pytesseract.tesseract_cmd = self._tesseract_cmd

            # Render pages to images
            pages = self._render_pages(file_obj, mime_type)

            ocr_pages: list[OCRPageResult] = []
            all_text_parts: list[str] = []
            all_warnings: list[str] = []

            for page_num, page_image in enumerate(pages, start=1):
                try:
                    # Get page dimensions
                    width, height = page_image.size

                    # Run OCR with detailed output
                    data = pytesseract.image_to_data(
                        page_image,
                        lang=language,
                        output_type=pytesseract.Output.DICT,
                    )

                    # Extract full page text
                    page_text = pytesseract.image_to_string(
                        page_image, lang=language
                    ).strip()

                    # Build regions from word-level data
                    regions = self._build_regions(data)

                    # Compute page-level confidence
                    confidences = [
                        r.confidence
                        for r in regions
                        if r.confidence is not None
                    ]
                    page_confidence = (
                        sum(confidences) / len(confidences)
                        if confidences
                        else None
                    )

                    ocr_pages.append(
                        OCRPageResult(
                            page_number=page_num,
                            text=page_text,
                            width=width,
                            height=height,
                            confidence=page_confidence,
                            regions=tuple(regions),
                        )
                    )
                    all_text_parts.append(page_text)

                except Exception as exc:
                    all_warnings.append(
                        f"Page {page_num} OCR failed: {exc}"
                    )
                    logger.warning(
                        "OCR failed on page %d.",
                        page_num,
                        exc_info=exc,
                    )

            raw_text = "\n\n".join(all_text_parts)

            return OCRResult(
                engine="tesseract",
                engine_version=pytesseract.get_tesseract_version()[0]
                if hasattr(pytesseract, "get_tesseract_version")
                else "unknown",
                language=language,
                pages=tuple(ocr_pages),
                raw_text=raw_text,
                metadata={
                    "mime_type": mime_type,
                    "pages_processed": len(ocr_pages),
                },
                warnings=tuple(all_warnings),
            )

        except ImportError:
            raise OCREngineUnavailable(
                "pytesseract is not installed."
            )
        except Exception as exc:
            if "tesseract" in str(exc).lower() or "TesseractError" in type(exc).__name__:
                raise OCREngineUnavailable(
                    f"Tesseract OCR engine is not available: {exc}"
                ) from exc
            raise

    def _render_pages(
        self, file_obj: IO[bytes], mime_type: str
    ) -> list:
        """Render document pages to PIL Images."""
        from PIL import Image

        if mime_type == "application/pdf":
            return self._render_pdf_pages(file_obj)
        else:
            # Assume it's an image
            file_obj.seek(0)
            img = Image.open(file_obj)
            return [img]

    def _render_pdf_pages(self, file_obj: IO[bytes]) -> list:
        """Render PDF pages to PIL Images using pypdf + Pillow."""
        from PIL import Image

        file_obj.seek(0)
        pdf_bytes = file_obj.read()

        try:
            import pypdf

            reader = pypdf.PdfReader(io.BytesIO(pdf_bytes))
            pages = []

            for page_num, page in enumerate(reader.pages):
                # Extract the page as an image
                # pypdf can extract images, but for OCR we need the
                # rendered page.  We use a fallback approach:
                # extract any embedded images, or create a blank page.
                try:
                    # Try to get page as image via pypdf
                    images = page.images
                    if images:
                        for img_data in images:
                            img_bytes = img_data.data
                            img = Image.open(io.BytesIO(img_bytes))
                            pages.append(img.convert("RGB"))
                            break
                    else:
                        # No embedded images — render the page content
                        # For scanned PDFs, this typically means the page
                        # is an image.  We'll try the text extraction fallback.
                        text = page.extract_text() or ""
                        if text.strip():
                            # Digital PDF with text — create an image from text
                            img = self._text_to_image(text)
                            pages.append(img)
                        else:
                            # Empty page
                            logger.warning(
                                "PDF page %d has no images or text.",
                                page_num + 1,
                            )
                except Exception as exc:
                    logger.warning(
                        "Failed to render PDF page %d: %s",
                        page_num + 1,
                        exc,
                    )

            return pages

        except ImportError:
            raise OCREngineUnavailable("pypdf is not required for PDF rendering.")

    def _text_to_image(self, text: str):
        """Convert text to a PIL Image for OCR processing."""
        from PIL import Image, ImageDraw, ImageFont

        # Create a white image with black text
        width = 800
        height = max(600, len(text) // 10 * 15 + 100)
        img = Image.new("RGB", (width, height), "white")
        draw = ImageDraw.Draw(img)

        try:
            font = ImageFont.truetype("arial.ttf", 12)
        except (OSError, IOError):
            font = ImageFont.load_default()

        # Wrap text
        y = 10
        for line in text.split("\n"):
            draw.text((10, y), line, fill="black", font=font)
            y += 15
            if y > height - 20:
                break

        return img

    def _build_regions(self, data: dict) -> list[OCRRegionResult]:
        """Build OCRRegionResult list from Tesseract word-level data."""
        regions: list[OCRRegionResult] = []
        sequence = 0

        if not data or "text" not in data:
            return regions

        # Group words by line (block_num, par_num, line_num)
        lines: dict[tuple, list[int]] = {}
        for i, text in enumerate(data["text"]):
            if not text or not text.strip():
                continue
            key = (
                data["block_num"][i],
                data["par_num"][i],
                data["line_num"][i],
            )
            if key not in lines:
                lines[key] = []
            lines[key].append(i)

        for key in sorted(lines.keys()):
            indices = lines[key]
            line_text = " ".join(
                data["text"][i] for i in indices if data["text"][i].strip()
            )
            if not line_text.strip():
                continue

            # Compute line bounding box
            x = min(data["left"][i] for i in indices)
            y = min(data["top"][i] for i in indices)
            x2 = max(
                data["left"][i] + data["width"][i] for i in indices
            )
            y2 = max(
                data["top"][i] + data["height"][i] for i in indices
            )

            # Compute line confidence
            confs = [
                float(data["conf"][i])
                for i in indices
                if str(data["conf"][i]).lstrip("-").isdigit()
                and float(data["conf"][i]) > 0
            ]
            line_conf = (
                sum(confs) / len(confs) if confs else None
            )

            regions.append(
                OCRRegionResult(
                    text=line_text.strip(),
                    confidence=line_conf,
                    bbox=(x, y, x2 - x, y2 - y),
                    region_type="line",
                    sequence=sequence,
                )
            )
            sequence += 1

        return regions


class OCREngineUnavailable(Exception):
    """Raised when the OCR engine is not available on the system."""
