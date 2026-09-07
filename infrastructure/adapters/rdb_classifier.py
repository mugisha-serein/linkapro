"""RDB certificate classifier — deterministic keyword/structure analysis.

Classifies OCR text into one of three RDB certificate families:
  ENTERPRISE, DOMESTIC_COMPANY, FOREIGN_COMPANY

Uses title keywords, issuing authority patterns, and family-specific
label matching.  No LLM or ML involved.
"""

from __future__ import annotations

import re
import logging

from application.documents.classify_rdb_certificate import (
    ClassificationEvidence,
    ClassificationResult,
    IRDBCertificateClassifierPort,
)
from domain.documents.rdb_certificate import RDBCertificateFamily

logger = logging.getLogger(__name__)

# ── Classification patterns ────────────────────────────────────────

ENTERPRISE_TITLE_KEYWORDS = (
    "certificate of registration",
    "enterprise registration",
    "certificate of domestic enterprise",
    "enterprise",
)

DOMESTIC_TITLE_KEYWORDS = (
    "certificate of incorporation",
    "domestic company",
    "certificate of registration of a domestic company",
    "incorporation",
)

FOREIGN_TITLE_KEYWORDS = (
    "foreign company",
    "certificate of registration of a foreign company",
    "foreign",
)

ENTERPRISE_LABEL_SIGNALS = (
    "enterprise name",
    "business name",
    "owner name",
    "business owner",
)

DOMESTIC_LABEL_SIGNALS = (
    "company name",
    "managing director",
    "company type",
    "legal form",
    "category",
)

FOREIGN_LABEL_SIGNALS = (
    "parent company",
    "representative",
    "country of incorporation",
    "foreign company name",
)


def _normalize(text: str) -> str:
    """Lowercase and collapse whitespace for matching."""
    return re.sub(r"\s+", " ", text.lower().strip())


def _keyword_score(text: str, keywords: tuple[str, ...]) -> tuple[float, list[str]]:
    """Score how many keywords appear in the text."""
    matches = []
    for kw in keywords:
        if kw in text:
            matches.append(kw)
    return (len(matches) / max(len(keywords), 1), matches)


class DeterministicRDBClassifier(IRDBCertificateClassifierPort):
    """Deterministic evidence-based RDB certificate classifier."""

    def classify(
        self, ocr_text: str, pages: list[dict]
    ) -> ClassificationResult:
        """Classify certificate family from OCR evidence."""
        normalized = _normalize(ocr_text)
        evidence_items: list[ClassificationEvidence] = []
        warnings: list[str] = []

        # Extract title (first ~200 chars typically contain the title)
        title_region = normalized[:500]

        # Score each family
        ent_title_score, ent_title_matches = _keyword_score(
            title_region, ENTERPRISE_TITLE_KEYWORDS
        )
        dom_title_score, dom_title_matches = _keyword_score(
            title_region, DOMESTIC_TITLE_KEYWORDS
        )
        foreign_title_score, foreign_title_matches = _keyword_score(
            title_region, FOREIGN_TITLE_KEYWORDS
        )

        ent_label_score, ent_label_matches = _keyword_score(
            normalized, ENTERPRISE_LABEL_SIGNALS
        )
        dom_label_score, dom_label_matches = _keyword_score(
            normalized, DOMESTIC_LABEL_SIGNALS
        )
        foreign_label_score, foreign_label_matches = _keyword_score(
            normalized, FOREIGN_LABEL_SIGNALS
        )

        # Combined scores (title weighted higher)
        ent_score = ent_title_score * 0.6 + ent_label_score * 0.4
        dom_score = dom_title_score * 0.6 + dom_label_score * 0.4
        foreign_score = foreign_title_score * 0.6 + foreign_label_score * 0.4

        scores = {
            RDBCertificateFamily.ENTERPRISE: ent_score,
            RDBCertificateFamily.DOMESTIC_COMPANY: dom_score,
            RDBCertificateFamily.FOREIGN_COMPANY: foreign_score,
        }

        best_family = max(scores, key=scores.get)  # type: ignore
        best_score = scores[best_family]

        # Build evidence
        if ent_title_matches:
            evidence_items.append(
                ClassificationEvidence(
                    reason="title_match",
                    detail=f"Enterprise title keywords: {ent_title_matches}",
                )
            )
        if dom_title_matches:
            evidence_items.append(
                ClassificationEvidence(
                    reason="title_match",
                    detail=f"Domestic title keywords: {dom_title_matches}",
                )
            )
        if foreign_title_matches:
            evidence_items.append(
                ClassificationEvidence(
                    reason="title_match",
                    detail=f"Foreign title keywords: {foreign_title_matches}",
                )
            )
        if ent_label_matches:
            evidence_items.append(
                ClassificationEvidence(
                    reason="label_match",
                    detail=f"Enterprise labels: {ent_label_matches}",
                )
            )
        if dom_label_matches:
            evidence_items.append(
                ClassificationEvidence(
                    reason="label_match",
                    detail=f"Domestic labels: {dom_label_matches}",
                )
            )
        if foreign_label_matches:
            evidence_items.append(
                ClassificationEvidence(
                    reason="label_match",
                    detail=f"Foreign labels: {foreign_label_matches}",
                )
            )

        # Low confidence = unclassified
        if best_score < 0.2:
            warnings.append("LOW_CONFIDENCE_CLASSIFICATION")
            return ClassificationResult(
                family=None,
                confidence=best_score,
                evidence=tuple(evidence_items),
                warnings=tuple(warnings),
            )

        return ClassificationResult(
            family=best_family,
            confidence=min(best_score, 1.0),
            evidence=tuple(evidence_items),
            warnings=tuple(warnings),
        )
