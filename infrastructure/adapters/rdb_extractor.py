"""RDB field extractor — deterministic label-value pair extraction.

Extracts candidate RDB registration fields from OCR page/region evidence
using label detection and neighboring value region analysis.
"""

from __future__ import annotations

import re
import logging

from application.documents.extract_rdb_fields import ExtractionResult, IRDBCertificateExtractorPort
from domain.documents.rdb_certificate import (
    RDBCertificateFamily,
    get_schema,
    RDBFieldDefinition,
)
from domain.documents.rdb_extraction import (
    BusinessActivityCandidate,
    FieldEvidence,
    ParentCompanyCandidate,
    RDBRegistrationCandidate,
    ResponsiblePersonCandidate,
)

logger = logging.getLogger(__name__)


def _normalize_label(text: str) -> str:
    """Normalize a label for matching (lowercase, strip punctuation)."""
    return re.sub(r"[:\-_.,]+", " ", text.lower()).strip()


def _ocr_tolerance_match(pattern: str, text: str) -> bool:
    """Match with OCR corruption tolerance for common substitutions."""
    # Common OCR confusions: O/0, l/1, I/1, etc.
    normalized_pattern = pattern.lower()
    normalized_text = text.lower()
    if normalized_pattern in normalized_text:
        return True
    # Try with common OCR substitutions
    tolerant = normalized_pattern.replace("l", "[l1i]").replace("o", "[o0]")
    try:
        return bool(re.search(tolerant, normalized_text))
    except re.error:
        return False


class RDBFieldExtractor(IRDBCertificateExtractorPort):
    """Deterministic label-value pair field extractor."""

    EXTRACTOR_VERSION = "1.0.0"

    def extract(
        self,
        ocr_text: str,
        pages: list[dict],
        family: RDBCertificateFamily,
    ) -> ExtractionResult:
        """Extract candidate RDB fields from OCR evidence."""
        schema = get_schema(family)
        field_evidence: list[FieldEvidence] = []
        warnings: list[str] = []

        # Build flat region list with page info
        all_regions = []
        for page_data in pages:
            page_num = page_data.get("page_number", 0)
            for region in page_data.get("regions", []):
                all_regions.append({
                    "text": region.get("text", ""),
                    "bbox": region.get("bbox"),
                    "confidence": region.get("confidence"),
                    "page_number": page_num,
                })

        # Extract each field from schema
        extracted_values: dict[str, str | None] = {}
        for field_def in schema:
            value, evidence = self._extract_field(
                field_def, all_regions, ocr_text
            )
            extracted_values[field_def.field_name] = value
            if evidence:
                field_evidence.append(evidence)
            if value is None and field_def.requiredness.value == "required":
                warnings.append(f"MISSING_REQUIRED_FIELD:{field_def.field_name}")

        # Build responsible person
        responsible_person = None
        rp_name = extracted_values.get("responsible_person_name")
        if rp_name:
            role_map = {
                RDBCertificateFamily.ENTERPRISE: "BUSINESS_OWNER",
                RDBCertificateFamily.DOMESTIC_COMPANY: "MANAGING_DIRECTOR",
                RDBCertificateFamily.FOREIGN_COMPANY: "FOREIGN_COMPANY_REPRESENTATIVE",
            }
            responsible_person = ResponsiblePersonCandidate(
                role=role_map.get(family),
                full_name=rp_name,
                identity_document_type=extracted_values.get(
                    "identity_document_type",
                    extracted_values.get("owner_identity_document_type"),
                ),
                identity_document_number=extracted_values.get(
                    "identity_document_number",
                    extracted_values.get("owner_identity_document_number"),
                ),
            )

        # Build parent company (foreign only)
        parent_company = None
        if family == RDBCertificateFamily.FOREIGN_COMPANY:
            pc_name = extracted_values.get("parent_company_name")
            if pc_name:
                parent_company = ParentCompanyCandidate(
                    parent_company_name=pc_name,
                    parent_company_incorporation_country=extracted_values.get(
                        "parent_company_incorporation_country"
                    ),
                    parent_company_address=extracted_values.get(
                        "parent_company_address"
                    ),
                    parent_company_registration_identifier=extracted_values.get(
                        "parent_company_registration_identifier"
                    ),
                )

        # Build activities
        activities: list[BusinessActivityCandidate] = []
        raw_activities = extracted_values.get("business_activities")
        if raw_activities:
            for act_text in raw_activities.split("\n"):
                act_text = act_text.strip()
                if act_text:
                    activities.append(
                        BusinessActivityCandidate(description=act_text)
                    )

        candidate = RDBRegistrationCandidate(
            certificate_family=family,
            classification_confidence=None,
            legal_name=extracted_values.get("legal_name"),
            business_name=extracted_values.get("business_name"),
            registration_identifier=extracted_values.get("registration_identifier"),
            registration_date=extracted_values.get("registration_date"),
            issue_date=extracted_values.get("issue_date"),
            printing_date=extracted_values.get("printing_date"),
            category=extracted_values.get("category"),
            legal_form=extracted_values.get("legal_form"),
            registered_address=extracted_values.get("registered_address"),
            phone=extracted_values.get("phone"),
            email=extracted_values.get("email"),
            po_box=extracted_values.get("po_box"),
            responsible_person=responsible_person,
            parent_company=parent_company,
            business_activities=tuple(activities),
            field_evidence=tuple(field_evidence),
            warnings=tuple(warnings),
        )

        return ExtractionResult(
            candidate=candidate,
            warnings=tuple(warnings),
        )

    def _extract_field(
        self,
        field_def: RDBFieldDefinition,
        regions: list[dict],
        full_text: str,
    ) -> tuple[str | None, FieldEvidence | None]:
        """Extract a single field value from regions."""
        # Try each alias
        for alias in field_def.aliases:
            value, evidence = self._find_label_value_pair(
                alias, regions, full_text, field_def.field_name
            )
            if value:
                return value, evidence

        # Fallback: try regex on full text for date fields
        if field_def.semantic_type.value == "date":
            value = self._extract_date_from_text(
                field_def.field_name, full_text
            )
            if value:
                return value, FieldEvidence(
                    field_name=field_def.field_name,
                    raw_value=value,
                    candidate_value=value,
                    confidence=None,
                    extraction_method="regex_fallback",
                    extractor_version=self.EXTRACTOR_VERSION,
                )

        return None, None

    def _find_label_value_pair(
        self,
        label: str,
        regions: list[dict],
        full_text: str,
        field_name: str,
    ) -> tuple[str | None, FieldEvidence | None]:
        """Find a label and its neighboring value in OCR regions."""
        normalized_label = _normalize_label(label)

        for i, region in enumerate(regions):
            region_text = region.get("text", "")
            if _ocr_tolerance_match(normalized_label, _normalize_label(region_text)):
                # Found the label region — look for value in next region(s)
                value = self._extract_neighboring_value(
                    regions, i, region_text
                )
                if value:
                    return value, FieldEvidence(
                        field_name=field_name,
                        raw_value=value,
                        candidate_value=value,
                        confidence=region.get("confidence"),
                        page_number=region.get("page_number"),
                        bounding_box=tuple(region["bbox"])
                        if region.get("bbox")
                        else None,
                        source_text=region_text,
                        extraction_method="label_value_pair",
                        extractor_version=self.EXTRACTOR_VERSION,
                    )

        # Fallback: search full text with pattern
        for alias in [label]:
            pattern = re.escape(alias) + r"[:\s]+(.+?)(?:\n|$)"
            match = re.search(pattern, full_text, re.IGNORECASE)
            if match:
                value = match.group(1).strip()
                if value:
                    return value, FieldEvidence(
                        field_name=field_name,
                        raw_value=value,
                        candidate_value=value,
                        confidence=None,
                        source_text=match.group(0),
                        extraction_method="regex_fallback",
                        extractor_version=self.EXTRACTOR_VERSION,
                    )

        return None, None

    def _extract_neighboring_value(
        self,
        regions: list[dict],
        label_index: int,
        label_text: str,
    ) -> str | None:
        """Extract value from the region(s) following a label."""
        # Check if value is on the same line after the label
        label_region = regions[label_index]
        label_bbox = label_region.get("bbox")

        if label_bbox:
            # Value might be to the right of the label on the same line
            # or on the next line
            for j in range(label_index + 1, min(label_index + 3, len(regions))):
                next_region = regions[j]
                next_bbox = next_region.get("bbox")
                next_text = next_region.get("text", "").strip()

                if not next_text:
                    continue

                if next_bbox:
                    # Same line: value is to the right
                    if (
                        abs(next_bbox[1] - label_bbox[1]) < 30
                        and next_bbox[0] > label_bbox[0]
                    ):
                        return next_text
                    # Next line: value is below
                    if next_bbox[1] > label_bbox[1]:
                        return next_text
                else:
                    return next_text
        else:
            # No bounding box — just take the next non-empty region
            for j in range(label_index + 1, min(label_index + 3, len(regions))):
                next_text = regions[j].get("text", "").strip()
                if next_text:
                    return next_text

        return None

    def _extract_date_from_text(
        self, field_name: str, text: str
    ) -> str | None:
        """Extract a date value using common date patterns."""
        date_patterns = [
            r"(\d{1,2}[/-]\d{1,2}[/-]\d{4})",
            r"(\d{4}[/-]\d{1,2}[/-]\d{1,2})",
            r"(\d{1,2}\s+\w+\s+\d{4})",
        ]
        for pattern in date_patterns:
            match = re.search(pattern, text)
            if match:
                return match.group(1).strip()
        return None
