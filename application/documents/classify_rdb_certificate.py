"""RDB certificate classifier port and result types.

The classifier determines which RDB certificate family an OCR evidence
record belongs to.  It is deterministic and evidence-based.

Application defines the port; Infrastructure implements it.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field

from domain.documents.rdb_certificate import RDBCertificateFamily


@dataclass(frozen=True)
class ClassificationEvidence:
    """Evidence for why a classification was reached."""

    reason: str
    detail: str = ""


@dataclass(frozen=True)
class ClassificationResult:
    """Result of certificate family classification.

    family=None means UNCLASSIFIED.
    """

    family: RDBCertificateFamily | None = None
    confidence: float = 0.0
    evidence: tuple[ClassificationEvidence, ...] = ()
    warnings: tuple[str, ...] = ()


class IRDBCertificateClassifierPort(ABC):
    """Abstract port for RDB certificate classification.

    Infrastructure implements this with deterministic keyword/structure
    analysis.  The Application depends on this port.
    """

    @abstractmethod
    def classify(self, ocr_text: str, pages: list[dict]) -> ClassificationResult:
        """Classify the certificate family from OCR evidence.

        Args:
            ocr_text: Full raw OCR text from the document.
            pages: Structured page data (list of dicts with regions).

        Returns:
            ClassificationResult with family, confidence, and evidence.
        """
        ...
