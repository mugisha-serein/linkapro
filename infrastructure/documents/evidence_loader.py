"""Evidence loader — loads OCR evidence for RDB extraction processing."""

from __future__ import annotations

import uuid
from interface.documents.models import OCREvidence as OCREvidenceModel


class DjangoEvidenceLoader:
    """Loads OCR evidence from the database for RDB extraction."""

    def load_for_processing_run(
        self, processing_run_id: uuid.UUID
    ) -> dict:
        """Load OCR evidence for a processing run.

        Returns a dict with 'raw_text' and 'pages' keys.
        """
        evidence = OCREvidenceModel.objects.filter(
            processing_run_id=processing_run_id
        ).first()

        if evidence is None:
            raise ValueError(
                f"OCR evidence not found for processing run {processing_run_id}"
            )

        return {
            "raw_text": evidence.raw_text,
            "pages": evidence.pages or [],
        }
