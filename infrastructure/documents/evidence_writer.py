"""Evidence writer — persists OCR evidence to the database.

Stores OCR evidence as structured JSON in the OCREvidence model.
The evidence is immutable once persisted.
"""

from __future__ import annotations

import json
import uuid
import logging

from domain.documents.ocr_port import OCRResult

from interface.documents.models import OCREvidence as OCREvidenceModel

logger = logging.getLogger(__name__)


class DjangoEvidenceWriter:
    """Persists OCR evidence to the database."""

    def save_evidence(
        self,
        run_id: uuid.UUID,
        document_id: uuid.UUID,
        ocr_result: OCRResult,
    ) -> None:
        """Persist OCR evidence for a processing run.

        The evidence is stored as structured JSON.  Once saved,
        it must never be mutated — new OCR output creates a new
        ProcessingRun with new evidence.
        """
        pages_data = []
        for page in ocr_result.pages:
            regions_data = []
            for region in page.regions:
                regions_data.append({
                    "text": region.text,
                    "confidence": region.confidence,
                    "bbox": list(region.bbox) if region.bbox else None,
                    "region_type": region.region_type,
                    "sequence": region.sequence,
                })

            pages_data.append({
                "page_number": page.page_number,
                "text": page.text,
                "width": page.width,
                "height": page.height,
                "confidence": page.confidence,
                "regions": regions_data,
            })

        # Check for existing evidence (idempotency)
        existing = OCREvidenceModel.objects.filter(
            processing_run_id=run_id
        ).first()
        if existing is not None:
            # Evidence already persisted — safe no-op
            return

        OCREvidenceModel.objects.create(
            processing_run_id=run_id,
            document_id=document_id,
            engine=ocr_result.engine,
            engine_version=ocr_result.engine_version,
            language=ocr_result.language,
            raw_text=ocr_result.raw_text,
            pages=pages_data,
            metadata=ocr_result.metadata,
            warnings=list(ocr_result.warnings),
        )
