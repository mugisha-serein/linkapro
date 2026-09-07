"""Infrastructure repository implementations for Application query ports.

These repositories map between Django ORM models and Application-layer
data dictionaries. They contain NO business logic.
"""

from __future__ import annotations

import uuid

from interface.documents.models import (
    CanonicalDocument,
    ExtractionRun,
    OCREvidence,
    RDBExtractionCandidate,
    ReviewCase as ReviewCaseModel,
    ValidationFieldResult,
    ValidationFinding,
    ValidationRun,
    VerificationCase,
    Promotion,
)


class DjangoOCREvidenceRepository:
    """Django ORM implementation of OCREvidenceRepository."""

    def get_by_document_id(self, document_id: uuid.UUID) -> dict | None:
        evidence = OCREvidence.objects.filter(document_id=document_id).first()
        if evidence is None:
            return None
        return {
            "id": str(evidence.id),
            "processing_run_id": str(evidence.processing_run_id),
            "document_id": str(evidence.document_id),
            "engine": evidence.engine,
            "engine_version": evidence.engine_version,
            "language": evidence.language,
            "raw_text": evidence.raw_text,
            "pages": evidence.pages or [],
            "metadata": evidence.metadata or {},
            "warnings": evidence.warnings or [],
            "created_at": evidence.created_at,
        }

    def get_pages_by_document_id(self, document_id: uuid.UUID) -> list[dict]:
        evidence = OCREvidence.objects.filter(document_id=document_id).first()
        if evidence is None:
            return []
        return evidence.pages or []


class DjangoExtractionRepository:
    """Django ORM implementation of ExtractionRepository."""

    def get_latest_by_document_id(self, document_id: uuid.UUID) -> dict | None:
        run = ExtractionRun.objects.filter(document_id=document_id).order_by("-created_at").first()
        if run is None:
            return None
        return {
            "id": str(run.id),
            "document_id": str(run.document_id),
            "processing_run_id": str(run.processing_run_id),
            "certificate_family": run.certificate_family,
            "classification_confidence": run.classification_confidence,
            "extractor_name": run.extractor_name,
            "extractor_version": run.extractor_version,
            "status": run.status,
            "error_code": run.error_code,
            "error_message": run.error_message,
            "created_at": run.created_at,
            "updated_at": run.updated_at,
        }

    def get_candidate_by_document_id(self, document_id: uuid.UUID) -> dict | None:
        candidate = RDBExtractionCandidate.objects.filter(document_id=document_id).first()
        if candidate is None:
            return None
        return {
            "id": str(candidate.id),
            "extraction_run_id": str(candidate.extraction_run_id),
            "document_id": str(candidate.document_id),
            "processing_run_id": str(candidate.processing_run_id),
            "certificate_family": candidate.certificate_family,
            "classification_confidence": candidate.classification_confidence,
            "legal_name": candidate.legal_name,
            "business_name": candidate.business_name,
            "registration_identifier": candidate.registration_identifier,
            "registration_date": candidate.registration_date,
            "issue_date": candidate.issue_date,
            "printing_date": candidate.printing_date,
            "category": candidate.category,
            "legal_form": candidate.legal_form,
            "registered_address": candidate.registered_address,
            "phone": candidate.phone,
            "email": candidate.email,
            "po_box": candidate.po_box,
            "responsible_person": candidate.responsible_person,
            "parent_company": candidate.parent_company,
            "business_activities": candidate.business_activities or [],
            "warnings": candidate.warnings or [],
            "created_at": candidate.created_at,
        }


class DjangoValidationRepository:
    """Django ORM implementation of ValidationRepository."""

    def get_latest_by_document_id(self, document_id: uuid.UUID) -> dict | None:
        run = ValidationRun.objects.filter(document_id=document_id).order_by("-created_at").first()
        if run is None:
            return None
        return {
            "id": str(run.id),
            "document_id": str(run.document_id),
            "extraction_run_id": str(run.extraction_run_id),
            "status": run.status,
            "validator_name": run.validator_name,
            "validator_version": run.validator_version,
            "overall_result": run.overall_result,
            "error_code": run.error_code,
            "error_message": run.error_message,
            "started_at": run.started_at,
            "completed_at": run.completed_at,
            "created_at": run.created_at,
            "updated_at": run.updated_at,
        }

    def get_findings_by_document_id(self, document_id: uuid.UUID) -> list[dict]:
        findings = ValidationFinding.objects.filter(document_id=document_id)
        return [
            {
                "id": str(f.id),
                "validation_run_id": str(f.validation_run_id),
                "document_id": str(f.document_id),
                "extraction_run_id": str(f.extraction_run_id),
                "field": f.field,
                "code": f.code,
                "severity": f.severity,
                "message": f.message,
                "actual_value": f.actual_value,
                "requires_review": f.requires_review,
                "created_at": f.created_at,
            }
            for f in findings
        ]

    def get_field_results_by_document_id(self, document_id: uuid.UUID) -> list[dict]:
        results = ValidationFieldResult.objects.filter(document_id=document_id)
        return [
            {
                "id": str(fr.id),
                "validation_run_id": str(fr.validation_run_id),
                "field": fr.field,
                "status": fr.status,
                "candidate_value": fr.candidate_value,
                "confidence": fr.confidence,
                "created_at": fr.created_at,
            }
            for fr in results
        ]

    def get_history_by_document_id(self, document_id: uuid.UUID) -> list[dict]:
        runs = ValidationRun.objects.filter(document_id=document_id).order_by("-created_at")
        return [
            {
                "id": str(r.id),
                "document_id": str(r.document_id),
                "extraction_run_id": str(r.extraction_run_id),
                "status": r.status,
                "validator_name": r.validator_name,
                "validator_version": r.validator_version,
                "overall_result": r.overall_result,
                "error_code": r.error_code,
                "error_message": r.error_message,
                "started_at": r.started_at,
                "completed_at": r.completed_at,
                "created_at": r.created_at,
                "updated_at": r.updated_at,
            }
            for r in runs
        ]


class DjangoDocumentQueryRepository:
    """Django ORM implementation of DocumentRepository for query purposes."""

    def get_by_id(self, document_id: uuid.UUID) -> object | None:
        try:
            return CanonicalDocument.objects.get(id=document_id)
        except CanonicalDocument.DoesNotExist:
            return None

    def get_pipeline_status(self, document_id: uuid.UUID) -> dict:
        """Build consolidated pipeline status from actual data."""
        pipeline = {
            "document": {"status": "UNKNOWN"},
            "ocr": {"status": "NOT_STARTED"},
            "extraction": {"status": "NOT_STARTED"},
            "validation": {"status": "NOT_STARTED"},
            "review": {"status": "NOT_STARTED"},
            "official_verification": {"status": "NOT_STARTED"},
            "promotion": {"status": "NOT_STARTED"},
            "business_status": {"status": "UNKNOWN"},
        }

        # Document
        try:
            doc = CanonicalDocument.objects.get(id=document_id)
            pipeline["document"]["status"] = doc.status.upper()
        except CanonicalDocument.DoesNotExist:
            return pipeline

        # OCR
        ocr = OCREvidence.objects.filter(document_id=document_id).first()
        if ocr:
            pipeline["ocr"]["status"] = "COMPLETED"
            pipeline["ocr"]["engine"] = ocr.engine
            pipeline["ocr"]["language"] = ocr.language

        # Extraction
        extraction = ExtractionRun.objects.filter(document_id=document_id).order_by("-created_at").first()
        if extraction:
            pipeline["extraction"]["status"] = extraction.status.upper()
            pipeline["extraction"]["certificate_family"] = extraction.certificate_family

        # Validation
        validation = ValidationRun.objects.filter(document_id=document_id).order_by("-created_at").first()
        if validation:
            pipeline["validation"]["status"] = validation.status.upper()
            pipeline["validation"]["overall_result"] = validation.overall_result

        # Review
        review = ReviewCaseModel.objects.filter(document_id=document_id).order_by("-created_at").first()
        if review:
            pipeline["review"]["status"] = review.status.upper()

        # Official Verification
        verification = VerificationCase.objects.filter(document_id=document_id).order_by("-created_at").first()
        if verification:
            pipeline["official_verification"]["status"] = verification.status.upper()

        # Promotion
        if verification:
            promotion = Promotion.objects.filter(document_id=document_id).order_by("-created_at").first()
            if promotion:
                pipeline["promotion"]["status"] = promotion.status.upper()

        return pipeline
