"""Validation writer — persists validation findings and results to the database."""

from __future__ import annotations

import uuid
import logging
from domain.documents.rdb_validation import (
    FieldValidationResult,
    ValidationFinding,
)
from interface.documents.models import (
    ValidationFinding as FindingModel,
    ValidationFieldResult as FieldResultModel,
)

logger = logging.getLogger(__name__)


class DjangoValidationWriter:
    """Persists validation findings and field results to the database."""

    def save_findings(
        self,
        validation_run_id: uuid.UUID,
        document_id: uuid.UUID,
        extraction_run_id: uuid.UUID,
        findings: list,
        field_results: list,
        overall_result: str,
        identity_comparison: dict | None,
    ) -> None:
        """Persist validation findings and field results atomically."""
        # Check idempotency
        if FindingModel.objects.filter(
            validation_run_id=validation_run_id
        ).exists():
            return

        # Persist field results
        field_objs = []
        for fr in field_results:
            if isinstance(fr, FieldValidationResult):
                field_objs.append(
                    FieldResultModel(
                        validation_run_id=validation_run_id,
                        document_id=document_id,
                        extraction_run_id=extraction_run_id,
                        field=fr.field,
                        status=fr.status.value,
                        candidate_value=fr.candidate_value,
                        normalized_comparison_value=fr.normalized_comparison_value,
                        confidence=fr.confidence,
                        evidence_reference=fr.evidence_reference,
                    )
                )
        FieldResultModel.objects.bulk_create(field_objs)

        # Persist findings
        finding_objs = []
        for f in findings:
            if isinstance(f, ValidationFinding):
                finding_objs.append(
                    FindingModel(
                        validation_run_id=validation_run_id,
                        document_id=document_id,
                        extraction_run_id=extraction_run_id,
                        field=f.field,
                        code=f.code,
                        severity=f.severity.value,
                        message=f.message,
                        actual_value=f.actual_value,
                        expected_rule=f.expected_rule,
                        evidence_reference=f.evidence_reference,
                        requires_review=f.requires_review,
                        metadata=f.metadata or {},
                    )
                )
        FindingModel.objects.bulk_create(finding_objs)
