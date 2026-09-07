"""RDB field extractor port and result types.

The extractor takes OCR evidence + a classified family and produces
candidate registration data with field-level evidence and provenance.

Application defines the port; Infrastructure implements it.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

from domain.documents.rdb_certificate import RDBCertificateFamily
from domain.documents.rdb_extraction import RDBRegistrationCandidate


@dataclass(frozen=True)
class ExtractionResult:
    """Result of RDB field extraction.

    Contains the candidate data and any warnings generated during
    extraction.  Candidate values are derived from OCR evidence
    and are NOT verified business truth.
    """

    candidate: RDBRegistrationCandidate
    warnings: tuple[str, ...] = ()


class IRDBCertificateExtractorPort(ABC):
    """Abstract port for RDB field extraction.

    Infrastructure implements this with label-matching and region
    analysis.  The Application depends on this port.
    """

    @abstractmethod
    def extract(
        self,
        ocr_text: str,
        pages: list[dict],
        family: RDBCertificateFamily,
    ) -> ExtractionResult:
        """Extract candidate RDB fields from OCR evidence.

        Args:
            ocr_text: Full raw OCR text.
            pages: Structured page data with regions.
            family: Classified certificate family.

        Returns:
            ExtractionResult with candidate data and warnings.
        """
        ...
