"""Application queries for document reads.

These queries replace direct ORM access in the Interface layer.
The Interface layer should never directly query ORM models for business operations.

Architecture:
    Interface → Application Query → Repository → Infrastructure
    NOT:
    Interface → Django ORM
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol


# ── Ports (Repository protocols) ────────────────────────────────────


class OCREvidenceRepository(Protocol):
    """Port for OCR evidence reads."""

    def get_by_document_id(self, document_id: uuid.UUID) -> dict | None: ...

    def get_pages_by_document_id(self, document_id: uuid.UUID) -> list[dict]: ...


class ExtractionRepository(Protocol):
    """Port for extraction run reads."""

    def get_latest_by_document_id(self, document_id: uuid.UUID) -> dict | None: ...

    def get_candidate_by_document_id(self, document_id: uuid.UUID) -> dict | None: ...


class ValidationRepository(Protocol):
    """Port for validation reads."""

    def get_latest_by_document_id(self, document_id: uuid.UUID) -> dict | None: ...

    def get_findings_by_document_id(self, document_id: uuid.UUID) -> list[dict]: ...

    def get_field_results_by_document_id(self, document_id: uuid.UUID) -> list[dict]: ...

    def get_history_by_document_id(self, document_id: uuid.UUID) -> list[dict]: ...


class DocumentRepository(Protocol):
    """Port for document reads."""

    def get_by_id(self, document_id: uuid.UUID) -> object | None: ...

    def get_pipeline_status(self, document_id: uuid.UUID) -> dict: ...


# ── DTOs ────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class OCREvidenceDTO:
    """DTO for OCR evidence."""

    id: str
    processing_run_id: str
    document_id: str
    engine: str
    engine_version: str
    language: str
    raw_text: str
    pages: list[dict] = field(default_factory=list)
    metadata: dict = field(default_factory=dict)
    warnings: list = field(default_factory=list)
    created_at: datetime | None = None


@dataclass(frozen=True)
class ExtractionRunDTO:
    """DTO for an extraction run."""

    id: str
    document_id: str
    processing_run_id: str
    certificate_family: str | None = None
    classification_confidence: float | None = None
    extractor_name: str | None = None
    extractor_version: str | None = None
    status: str = ""
    error_code: str | None = None
    error_message: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


@dataclass(frozen=True)
class CandidateDTO:
    """DTO for an extracted RDB candidate."""

    id: str
    extraction_run_id: str
    document_id: str
    processing_run_id: str
    certificate_family: str | None = None
    classification_confidence: float | None = None
    legal_name: str | None = None
    business_name: str | None = None
    registration_identifier: str | None = None
    registration_date: str | None = None
    issue_date: str | None = None
    printing_date: str | None = None
    category: str | None = None
    legal_form: str | None = None
    registered_address: str | None = None
    phone: str | None = None
    email: str | None = None
    po_box: str | None = None
    responsible_person: dict | None = None
    parent_company: dict | None = None
    business_activities: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    created_at: datetime | None = None


@dataclass(frozen=True)
class ValidationRunDTO:
    """DTO for a validation run."""

    id: str
    document_id: str
    extraction_run_id: str
    status: str = ""
    validator_name: str | None = None
    validator_version: str | None = None
    overall_result: str | None = None
    error_code: str | None = None
    error_message: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


@dataclass(frozen=True)
class ValidationFindingDTO:
    """DTO for a validation finding."""

    id: str
    validation_run_id: str
    document_id: str
    extraction_run_id: str
    field: str
    code: str
    severity: str
    message: str
    actual_value: str | None = None
    requires_review: bool = False
    created_at: datetime | None = None


@dataclass(frozen=True)
class ValidationFieldResultDTO:
    """DTO for a field validation result."""

    id: str
    validation_run_id: str
    field: str
    status: str
    candidate_value: str | None = None
    confidence: float | None = None
    created_at: datetime | None = None


@dataclass(frozen=True)
class ValidationDTO:
    """DTO for complete validation data."""

    run: ValidationRunDTO | None = None
    findings: list[ValidationFindingDTO] = field(default_factory=list)
    field_results: list[ValidationFieldResultDTO] = field(default_factory=list)


@dataclass(frozen=True)
class PipelineStatusDTO:
    """DTO for consolidated pipeline status."""

    document: dict = field(default_factory=dict)
    ocr: dict = field(default_factory=dict)
    extraction: dict = field(default_factory=dict)
    validation: dict = field(default_factory=dict)
    review: dict = field(default_factory=dict)
    official_verification: dict = field(default_factory=dict)
    promotion: dict = field(default_factory=dict)
    business_status: dict = field(default_factory=dict)


# ── Query Handlers ──────────────────────────────────────────────────


class DocumentQueryHandler:
    """Application query handler for document reads.

    All reads go through this handler, not directly through ORM.
    """

    def __init__(
        self,
        ocr_repo: OCREvidenceRepository,
        extraction_repo: ExtractionRepository,
        validation_repo: ValidationRepository,
        document_repo: DocumentRepository,
    ) -> None:
        self._ocr_repo = ocr_repo
        self._extraction_repo = extraction_repo
        self._validation_repo = validation_repo
        self._document_repo = document_repo

    def get_ocr_evidence(self, document_id: uuid.UUID) -> OCREvidenceDTO | None:
        """Get OCR evidence for a document."""
        data = self._ocr_repo.get_by_document_id(document_id)
        if data is None:
            return None
        return OCREvidenceDTO(
            id=data.get("id", ""),
            processing_run_id=data.get("processing_run_id", ""),
            document_id=data.get("document_id", str(document_id)),
            engine=data.get("engine", ""),
            engine_version=data.get("engine_version", ""),
            language=data.get("language", ""),
            raw_text=data.get("raw_text", ""),
            pages=data.get("pages", []),
            metadata=data.get("metadata", {}),
            warnings=data.get("warnings", []),
            created_at=data.get("created_at"),
        )

    def get_ocr_pages(self, document_id: uuid.UUID) -> list[dict]:
        """Get OCR pages for a document."""
        return self._ocr_repo.get_pages_by_document_id(document_id)

    def get_extraction_run(self, document_id: uuid.UUID) -> ExtractionRunDTO | None:
        """Get latest extraction run for a document."""
        data = self._extraction_repo.get_latest_by_document_id(document_id)
        if data is None:
            return None
        return ExtractionRunDTO(
            id=data.get("id", ""),
            document_id=data.get("document_id", str(document_id)),
            processing_run_id=data.get("processing_run_id", ""),
            certificate_family=data.get("certificate_family"),
            classification_confidence=data.get("classification_confidence"),
            extractor_name=data.get("extractor_name"),
            extractor_version=data.get("extractor_version"),
            status=data.get("status", ""),
            error_code=data.get("error_code"),
            error_message=data.get("error_message"),
            created_at=data.get("created_at"),
            updated_at=data.get("updated_at"),
        )

    def get_candidate(self, document_id: uuid.UUID) -> CandidateDTO | None:
        """Get extracted candidate for a document."""
        data = self._extraction_repo.get_candidate_by_document_id(document_id)
        if data is None:
            return None
        return CandidateDTO(
            id=data.get("id", ""),
            extraction_run_id=data.get("extraction_run_id", ""),
            document_id=data.get("document_id", str(document_id)),
            processing_run_id=data.get("processing_run_id", ""),
            certificate_family=data.get("certificate_family"),
            classification_confidence=data.get("classification_confidence"),
            legal_name=data.get("legal_name"),
            business_name=data.get("business_name"),
            registration_identifier=data.get("registration_identifier"),
            registration_date=data.get("registration_date"),
            issue_date=data.get("issue_date"),
            printing_date=data.get("printing_date"),
            category=data.get("category"),
            legal_form=data.get("legal_form"),
            registered_address=data.get("registered_address"),
            phone=data.get("phone"),
            email=data.get("email"),
            po_box=data.get("po_box"),
            responsible_person=data.get("responsible_person"),
            parent_company=data.get("parent_company"),
            business_activities=data.get("business_activities", []),
            warnings=data.get("warnings", []),
            created_at=data.get("created_at"),
        )

    def get_validation(self, document_id: uuid.UUID) -> ValidationDTO:
        """Get complete validation data for a document."""
        run_data = self._validation_repo.get_latest_by_document_id(document_id)
        findings_data = self._validation_repo.get_findings_by_document_id(document_id)
        field_results_data = self._validation_repo.get_field_results_by_document_id(document_id)

        run = None
        if run_data:
            run = ValidationRunDTO(
                id=run_data.get("id", ""),
                document_id=run_data.get("document_id", str(document_id)),
                extraction_run_id=run_data.get("extraction_run_id", ""),
                status=run_data.get("status", ""),
                validator_name=run_data.get("validator_name"),
                validator_version=run_data.get("validator_version"),
                overall_result=run_data.get("overall_result"),
                error_code=run_data.get("error_code"),
                error_message=run_data.get("error_message"),
                started_at=run_data.get("started_at"),
                completed_at=run_data.get("completed_at"),
                created_at=run_data.get("created_at"),
                updated_at=run_data.get("updated_at"),
            )

        findings = [
            ValidationFindingDTO(
                id=f.get("id", ""),
                validation_run_id=f.get("validation_run_id", ""),
                document_id=f.get("document_id", str(document_id)),
                extraction_run_id=f.get("extraction_run_id", ""),
                field=f.get("field", ""),
                code=f.get("code", ""),
                severity=f.get("severity", ""),
                message=f.get("message", ""),
                actual_value=f.get("actual_value"),
                requires_review=f.get("requires_review", False),
                created_at=f.get("created_at"),
            )
            for f in findings_data
        ]

        field_results = [
            ValidationFieldResultDTO(
                id=fr.get("id", ""),
                validation_run_id=fr.get("validation_run_id", ""),
                field=fr.get("field", ""),
                status=fr.get("status", ""),
                candidate_value=fr.get("candidate_value"),
                confidence=fr.get("confidence"),
                created_at=fr.get("created_at"),
            )
            for fr in field_results_data
        ]

        return ValidationDTO(run=run, findings=findings, field_results=field_results)

    def get_validation_history(self, document_id: uuid.UUID) -> list[ValidationRunDTO]:
        """Get validation history for a document."""
        runs_data = self._validation_repo.get_history_by_document_id(document_id)
        return [
            ValidationRunDTO(
                id=r.get("id", ""),
                document_id=r.get("document_id", str(document_id)),
                extraction_run_id=r.get("extraction_run_id", ""),
                status=r.get("status", ""),
                validator_name=r.get("validator_name"),
                validator_version=r.get("validator_version"),
                overall_result=r.get("overall_result"),
                error_code=r.get("error_code"),
                error_message=r.get("error_message"),
                started_at=r.get("started_at"),
                completed_at=r.get("completed_at"),
                created_at=r.get("created_at"),
                updated_at=r.get("updated_at"),
            )
            for r in runs_data
        ]

    def get_pipeline_status(self, document_id: uuid.UUID) -> PipelineStatusDTO:
        """Get consolidated pipeline status for a document."""
        data = self._document_repo.get_pipeline_status(document_id)
        return PipelineStatusDTO(
            document=data.get("document", {}),
            ocr=data.get("ocr", {}),
            extraction=data.get("extraction", {}),
            validation=data.get("validation", {}),
            review=data.get("review", {}),
            official_verification=data.get("official_verification", {}),
            promotion=data.get("promotion", {}),
            business_status=data.get("business_status", {}),
        )
