"""Django ORM implementation of ReviewCase repository and related persistence.

Implements the ReviewCaseRepository port and ResolvedCandidateWriter port
using Django ORM models.
"""

from __future__ import annotations

import uuid
from typing import Optional

from django.db import transaction
from django.db.models import F

from domain.documents.review import (
    ReviewCase,
    ReviewCorrection,
    ReviewDecision,
    ReviewDecisionType,
    ReviewStatus,
    ResolvedRDBCandidate,
)


class DjangoReviewCaseRepository:
    """Django ORM implementation of ReviewCaseRepository."""

    def get_by_id(self, review_case_id: uuid.UUID) -> Optional[ReviewCase]:
        from interface.documents.models import ReviewCase as ReviewCaseModel

        try:
            model = ReviewCaseModel.objects.get(id=review_case_id)
            return _model_to_domain(model)
        except ReviewCaseModel.DoesNotExist:
            return None

    def get_active_by_validation_run(
        self, validation_run_id: uuid.UUID
    ) -> Optional[ReviewCase]:
        from interface.documents.models import ReviewCase as ReviewCaseModel

        ACTIVE_STATUSES = [
            ReviewStatus.OPEN.value,
            ReviewStatus.ASSIGNED.value,
            ReviewStatus.IN_REVIEW.value,
        ]
        model = ReviewCaseModel.objects.filter(
            validation_run_id=validation_run_id,
            status__in=ACTIVE_STATUSES,
        ).first()
        if model is None:
            return None
        return _model_to_domain(model)

    def get_by_id_for_update(self, review_case_id: uuid.UUID) -> Optional[ReviewCase]:
        from interface.documents.models import ReviewCase as ReviewCaseModel

        try:
            model = ReviewCaseModel.objects.select_for_update().get(
                id=review_case_id
            )
            return _model_to_domain(model)
        except ReviewCaseModel.DoesNotExist:
            return None

    def save(self, case: ReviewCase) -> ReviewCase:
        from interface.documents.models import (
            ReviewCase as ReviewCaseModel,
            ReviewDecision as ReviewDecisionModel,
            ReviewCorrection as ReviewCorrectionModel,
            ResolvedRDBCandidate as ResolvedCandidateModel,
        )

        with transaction.atomic():
            model, _ = ReviewCaseModel.objects.update_or_create(
                id=case.id,
                defaults={
                    "document_id": case.document_id,
                    "validation_run_id": case.validation_run_id,
                    "extraction_run_id": case.extraction_run_id,
                    "processing_run_id": case.processing_run_id,
                    "status": case.status.value,
                    "assigned_reviewer_id": case.assigned_reviewer_id,
                    "assigned_at": case.assigned_at,
                    "metadata": case.metadata or {},
                },
            )

            # Persist decision (append-only)
            if case.decision:
                decision_model, created = ReviewDecisionModel.objects.update_or_create(
                    id=case.decision.id,
                    defaults={
                        "review_case_id": case.decision.review_case_id,
                        "reviewer_id": case.decision.reviewer_id,
                        "decision_type": case.decision.decision_type.value,
                        "reason": case.decision.reason,
                        "notes": case.decision.notes,
                    },
                )

                # Persist corrections
                if case.decision.corrections and created:
                    correction_models = [
                        ReviewCorrectionModel(
                            decision_id=case.decision.id,
                            review_case_id=case.id,
                            field_name=c.field_name,
                            original_candidate_value=c.original_candidate_value,
                            corrected_value=c.corrected_value,
                            reason=c.reason,
                            evidence_reference=c.evidence_reference,
                            reviewer_id=c.reviewer_id,
                        )
                        for c in case.decision.corrections
                    ]
                    ReviewCorrectionModel.objects.bulk_create(correction_models)

            # Persist resolved candidate
            if case.resolved_candidate:
                rc = case.resolved_candidate
                ResolvedCandidateModel.objects.update_or_create(
                    review_case_id=case.id,
                    defaults={
                        "source_candidate_id": rc.source_candidate_id,
                        "review_decision_id": rc.review_decision_id,
                        "document_id": case.document_id,
                        "certificate_family": rc.certificate_family,
                        "legal_name": rc.legal_name,
                        "registration_identifier": rc.registration_identifier,
                        "registration_date": rc.registration_date,
                        "issue_date": rc.issue_date,
                        "printing_date": rc.printing_date,
                        "business_name": rc.business_name,
                        "category": rc.category,
                        "legal_form": rc.legal_form,
                        "registered_address": rc.registered_address,
                        "phone": rc.phone,
                        "email": rc.email,
                        "po_box": rc.po_box,
                        "responsible_person": rc.responsible_person,
                        "parent_company": rc.parent_company,
                        "business_activities": list(rc.business_activities) if rc.business_activities else [],
                    },
                )

        return case

    def list_by_status(
        self,
        status: Optional[ReviewStatus] = None,
        offset: int = 0,
        limit: int = 50,
    ) -> list[ReviewCase]:
        from interface.documents.models import ReviewCase as ReviewCaseModel

        qs = ReviewCaseModel.objects.all()
        if status is not None:
            qs = qs.filter(status=status.value)
        qs = qs.order_by("-created_at")[offset : offset + limit]
        return [_model_to_domain(m) for m in qs]


class DjangoResolvedCandidateWriter:
    """Django ORM implementation of ResolvedCandidateWriter."""

    def save(self, resolved: ResolvedRDBCandidate) -> None:
        from interface.documents.models import ResolvedRDBCandidate as ResolvedModel

        ResolvedModel.objects.update_or_create(
            review_decision_id=resolved.review_decision_id,
            defaults={
                "source_candidate_id": resolved.source_candidate_id,
                "review_case_id": resolved.review_case_id,
                "document_id": uuid.uuid4(),  # Will be set by caller
                "certificate_family": resolved.certificate_family,
                "legal_name": resolved.legal_name,
                "registration_identifier": resolved.registration_identifier,
                "registration_date": resolved.registration_date,
                "issue_date": resolved.issue_date,
                "printing_date": resolved.printing_date,
                "business_name": resolved.business_name,
                "category": resolved.category,
                "legal_form": resolved.legal_form,
                "registered_address": resolved.registered_address,
                "phone": resolved.phone,
                "email": resolved.email,
                "po_box": resolved.po_box,
                "responsible_person": resolved.responsible_person,
                "parent_company": resolved.parent_company,
                "business_activities": list(resolved.business_activities) if resolved.business_activities else [],
            },
        )


class DjangoReviewEvidenceLoader:
    """Django ORM implementation of ReviewEvidenceLoader."""

    def load(self, document_id: uuid.UUID, validation_run_id: uuid.UUID) -> dict:
        from interface.documents.models import (
            CanonicalDocument,
            OCREvidence,
            RDBExtractionCandidate,
            RDBFieldEvidence,
            ValidationRun,
            ValidationFinding,
            ValidationFieldResult,
        )

        result = {}

        # Document
        try:
            doc = CanonicalDocument.objects.get(id=document_id)
            result["document"] = {
                "id": str(doc.id),
                "document_type": doc.document_type,
                "original_filename": doc.original_filename,
                "sha256": doc.sha256,
                "status": doc.status,
                "storage_reference": doc.storage_reference,
            }
        except CanonicalDocument.DoesNotExist:
            result["document"] = {}

        # OCR Evidence
        ocr = OCREvidence.objects.filter(document_id=document_id).first()
        if ocr:
            result["ocr_evidence"] = {
                "id": str(ocr.id),
                "engine": ocr.engine,
                "engine_version": ocr.engine_version,
                "language": ocr.language,
                "raw_text": ocr.raw_text,
                "pages": ocr.pages,
                "metadata": ocr.metadata,
            }
        else:
            result["ocr_evidence"] = {}

        # Candidate
        candidate = RDBExtractionCandidate.objects.filter(
            document_id=document_id
        ).first()
        if candidate:
            result["candidate"] = {
                "id": str(candidate.id),
                "certificate_family": candidate.certificate_family,
                "legal_name": candidate.legal_name,
                "registration_identifier": candidate.registration_identifier,
                "registration_date": candidate.registration_date,
                "issue_date": candidate.issue_date,
                "printing_date": candidate.printing_date,
                "business_name": candidate.business_name,
                "category": candidate.category,
                "legal_form": candidate.legal_form,
                "registered_address": candidate.registered_address,
                "phone": candidate.phone,
                "email": candidate.email,
                "po_box": candidate.po_box,
                "responsible_person": candidate.responsible_person,
                "parent_company": candidate.parent_company,
                "business_activities": candidate.business_activities,
            }
        else:
            result["candidate"] = {}

        # Validation
        val_run = ValidationRun.objects.filter(id=validation_run_id).first()
        val_findings = ValidationFinding.objects.filter(
            validation_run_id=validation_run_id
        )
        val_field_results = ValidationFieldResult.objects.filter(
            validation_run_id=validation_run_id
        )

        result["validation"] = {
            "run_id": str(val_run.id) if val_run else None,
            "overall_result": val_run.overall_result if val_run else None,
            "findings": [
                {
                    "field": f.field,
                    "code": f.code,
                    "severity": f.severity,
                    "message": f.message,
                    "requires_review": f.requires_review,
                }
                for f in val_findings
            ],
            "field_results": [
                {
                    "field": fr.field,
                    "status": fr.status,
                    "candidate_value": fr.candidate_value,
                }
                for fr in val_field_results
            ],
        }

        return result


def _model_to_domain(model) -> ReviewCase:
    """Convert a Django ReviewCase model to domain ReviewCase."""
    decision = None
    if hasattr(model, "decision_record"):
        dr = model.decision_record
        corrections = []
        if hasattr(dr, "corrections"):
            for c in dr.corrections.all():
                corrections.append(ReviewCorrection(
                    field_name=c.field_name,
                    original_candidate_value=c.original_candidate_value,
                    corrected_value=c.corrected_value,
                    reason=c.reason,
                    evidence_reference=c.evidence_reference,
                    reviewer_id=uuid.UUID(c.reviewer_id) if c.reviewer_id else uuid.uuid4(),
                    created_at=c.created_at,
                ))
        decision = ReviewDecision(
            id=dr.id,
            review_case_id=dr.review_case_id,
            reviewer_id=dr.reviewer_id,
            decision_type=ReviewDecisionType(dr.decision_type),
            reason=dr.reason or "",
            notes=dr.notes or "",
            corrections=tuple(corrections),
            created_at=dr.created_at,
        )

    return ReviewCase(
        id=model.id,
        document_id=model.document_id,
        validation_run_id=model.validation_run_id,
        extraction_run_id=model.extraction_run_id,
        processing_run_id=model.processing_run_id,
        status=ReviewStatus(model.status),
        assigned_reviewer_id=model.assigned_reviewer_id,
        assigned_at=model.assigned_at,
        decision=decision,
        metadata=model.metadata,
        created_at=model.created_at,
        updated_at=model.updated_at,
    )
