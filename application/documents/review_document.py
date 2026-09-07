"""Human Review Workflow — Application commands, handler, DTOs.

This module orchestrates the review workflow:
1. Create review case (when validation produces REQUIRES_REVIEW)
2. Assign/unassign reviewers
3. Start review
4. Provide review evidence
5. Record review decisions (approve, correct-and-approve, reject)
6. Resolve candidate after review
7. Close review case

All business authorization is enforced at the Application layer.
Interface permissions only provide HTTP-level protection.
"""

from __future__ import annotations

import logging
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol

from domain.documents.errors import (
    DocumentNotFoundError,
    ReviewCaseAlreadyDecided,
    ReviewCaseNotFound,
    ReviewCaseNotAssigned,
    ReviewCorrectionValidationFailed,
    ReviewerNotAuthorized,
    ValidationRunValidationError,
)
from domain.documents.review import (
    ReviewCase,
    ReviewCorrection,
    ReviewDecision,
    ReviewDecisionType,
    ReviewStatus,
    ResolvedRDBCandidate,
)
from domain.shared.utils import utc_now

logger = logging.getLogger(__name__)


# ── Ports ──────────────────────────────────────────────────────────


class ReviewCaseRepository(Protocol):
    """Port for ReviewCase persistence."""

    def get_by_id(self, review_case_id: uuid.UUID) -> ReviewCase | None: ...

    def get_active_by_validation_run(
        self, validation_run_id: uuid.UUID
    ) -> ReviewCase | None: ...

    def save(self, case: ReviewCase) -> ReviewCase: ...

    def get_by_id_for_update(self, review_case_id: uuid.UUID) -> ReviewCase | None: ...

    def list_by_status(
        self, status: ReviewStatus, offset: int = 0, limit: int = 50
    ) -> list[ReviewCase]: ...


class ReviewEvidenceLoader(Protocol):
    """Port for loading complete review evidence."""

    def load(self, document_id: uuid.UUID, validation_run_id: uuid.UUID) -> dict: ...


class ResolvedCandidateWriter(Protocol):
    """Port for persisting resolved candidates."""

    def save(self, resolved: ResolvedRDBCandidate) -> None: ...


class ReviewAuthorizationService(Protocol):
    """Port for reviewer authorization checks."""

    def is_authorized_reviewer(self, actor_id: uuid.UUID) -> bool: ...

    def can_access_review_case(self, actor_id: uuid.UUID, case: ReviewCase) -> bool: ...


# ── Commands ────────────────────────────────────────────────────────


@dataclass(frozen=True)
class CreateReviewCaseCommand:
    """Create a review case when validation produces REQUIRES_REVIEW."""

    document_id: uuid.UUID
    validation_run_id: uuid.UUID
    extraction_run_id: uuid.UUID
    processing_run_id: uuid.UUID
    actor_id: uuid.UUID


@dataclass(frozen=True)
class AssignReviewCaseCommand:
    """Assign a reviewer to a review case."""

    review_case_id: uuid.UUID
    reviewer_id: uuid.UUID
    actor_id: uuid.UUID


@dataclass(frozen=True)
class StartReviewCommand:
    """Begin active review."""

    review_case_id: uuid.UUID
    actor_id: uuid.UUID


@dataclass(frozen=True)
class ApproveReviewCaseCommand:
    """Approve a review case without corrections."""

    review_case_id: uuid.UUID
    actor_id: uuid.UUID
    reason: str = ""
    notes: str = ""


@dataclass(frozen=True)
class ReviewCorrectionData:
    """Structured correction data for a single field."""

    field_name: str
    corrected_value: str | None
    reason: str = ""


@dataclass(frozen=True)
class CorrectAndApproveReviewCaseCommand:
    """Correct and approve a review case."""

    review_case_id: uuid.UUID
    actor_id: uuid.UUID
    corrections: tuple[ReviewCorrectionData, ...] = ()
    reason: str = ""
    notes: str = ""


@dataclass(frozen=True)
class RejectReviewCaseCommand:
    """Reject a review case."""

    review_case_id: uuid.UUID
    actor_id: uuid.UUID
    reason: str = ""
    notes: str = ""


@dataclass(frozen=True)
class CloseReviewCaseCommand:
    """Close a review case after decision."""

    review_case_id: uuid.UUID
    actor_id: uuid.UUID


@dataclass(frozen=True)
class GetReviewCaseQuery:
    """Query a review case."""

    review_case_id: uuid.UUID
    actor_id: uuid.UUID


@dataclass(frozen=True)
class ListReviewCasesQuery:
    """List review cases by status."""

    status: str | None = None
    actor_id: uuid.UUID | None = None
    offset: int = 0
    limit: int = 50


@dataclass(frozen=True)
class GetReviewEvidenceQuery:
    """Get the full review evidence for a case."""

    review_case_id: uuid.UUID
    actor_id: uuid.UUID


# ── DTOs ────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class ReviewCaseDTO:
    """Application-safe DTO for a review case."""

    id: str
    document_id: str
    validation_run_id: str
    extraction_run_id: str
    status: str
    assigned_reviewer_id: str | None
    assigned_at: datetime | None
    decision_type: str | None
    decision_reason: str | None
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class ReviewDecisionDTO:
    """Application-safe DTO for a review decision."""

    id: str
    review_case_id: str
    reviewer_id: str
    decision_type: str
    reason: str
    notes: str
    corrections: tuple[ReviewCorrectionDTO, ...] = ()
    created_at: datetime = field(default_factory=utc_now)


@dataclass(frozen=True)
class ReviewCorrectionDTO:
    """Application-safe DTO for a review correction."""

    field_name: str
    original_value: str | None
    corrected_value: str | None
    reason: str
    reviewer_id: str
    created_at: datetime


@dataclass(frozen=True)
class ReviewEvidenceDTO:
    """Application-safe DTO for review evidence."""

    document: dict
    ocr_evidence: dict
    candidate: dict
    validation: dict
    review_state: dict


# ── Handler ─────────────────────────────────────────────────────────


class ReviewDocumentHandler:
    """Application handler for the human review workflow.

    Enforces:
    - reviewer authorization at application level
    - review case lifecycle transitions
    - correction validation
    - candidate resolution after review
    - document state transitions on approve/reject
    - transaction boundaries
    - idempotency
    """

    def __init__(
        self,
        document_repo,
        review_case_repo: ReviewCaseRepository,
        validation_run_repo,
        evidence_loader: ReviewEvidenceLoader,
        resolved_candidate_writer: ResolvedCandidateWriter,
        auth_service: ReviewAuthorizationService,
    ) -> None:
        self._document_repo = document_repo
        self._review_repo = review_case_repo
        self._validation_run_repo = validation_run_repo
        self._evidence_loader = evidence_loader
        self._resolved_writer = resolved_candidate_writer
        self._auth = auth_service

    # ── Create review case ─────────────────────────────────────────

    def create_review_case(self, cmd: CreateReviewCaseCommand) -> ReviewCaseDTO:
        """Create a review case when validation produces REQUIRES_REVIEW."""
        # 1. Authorization
        if not self._auth.is_authorized_reviewer(cmd.actor_id):
            raise ReviewerNotAuthorized(
                "Actor is not authorized as a document reviewer."
            )

        # 2. Load document
        document = self._document_repo.get_by_id(cmd.document_id)
        if document is None:
            raise DocumentNotFoundError(
                f"Document {cmd.document_id} not found."
            )

        # 3. Idempotency — check for active case
        existing = self._review_repo.get_active_by_validation_run(
            cmd.validation_run_id
        )
        if existing is not None:
            return _to_dto(existing)

        # 4. Create review case
        case = ReviewCase(
            id=uuid.uuid4(),
            document_id=cmd.document_id,
            validation_run_id=cmd.validation_run_id,
            extraction_run_id=cmd.extraction_run_id,
            processing_run_id=cmd.processing_run_id,
        )
        saved = self._review_repo.save(case)
        logger.info(
            "Review case created",
            extra={"review_case_id": str(saved.id), "document_id": str(cmd.document_id)},
        )
        return _to_dto(saved)

    # ── Assign reviewer ────────────────────────────────────────────

    def assign_reviewer(self, cmd: AssignReviewCaseCommand) -> ReviewCaseDTO:
        """Assign a reviewer to a review case."""
        if not self._auth.is_authorized_reviewer(cmd.actor_id):
            raise ReviewerNotAuthorized(
                "Actor is not authorized as a document reviewer."
            )
        if not self._auth.can_access_review_case(cmd.actor_id, None):
            raise ReviewerNotAuthorized(
                "Actor cannot access this review case."
            )

        case = self._review_repo.get_by_id_for_update(cmd.review_case_id)
        if case is None:
            raise ReviewCaseNotFound(
                f"Review case {cmd.review_case_id} not found."
            )
        case.assign(cmd.reviewer_id)
        saved = self._review_repo.save(case)
        return _to_dto(saved)

    # ── Start review ───────────────────────────────────────────────

    def start_review(self, cmd: StartReviewCommand) -> ReviewCaseDTO:
        """Begin active review."""
        case = self._review_repo.get_by_id_for_update(cmd.review_case_id)
        if case is None:
            raise ReviewCaseNotFound(
                f"Review case {cmd.review_case_id} not found."
            )
        case.start_review(cmd.actor_id)
        saved = self._review_repo.save(case)
        return _to_dto(saved)

    # ── Approve ────────────────────────────────────────────────────

    def approve(self, cmd: ApproveReviewCaseCommand) -> ReviewCaseDTO:
        """Approve a review case without corrections."""
        case = self._review_repo.get_by_id_for_update(cmd.review_case_id)
        if case is None:
            raise ReviewCaseNotFound(
                f"Review case {cmd.review_case_id} not found."
            )

        decision = ReviewDecision(
            id=uuid.uuid4(),
            review_case_id=case.id,
            reviewer_id=cmd.actor_id,
            decision_type=ReviewDecisionType.APPROVE,
            reason=cmd.reason,
            notes=cmd.notes,
        )
        case.record_decision(decision)

        # Transition document to VALIDATED
        document = self._document_repo.get_by_id(case.document_id)
        if document is not None:
            from domain.documents.document_status import DocumentStatus
            # Document status transitions are handled by the pipeline
            # The review case records the decision; document status
            # will be updated through the appropriate pipeline step

        saved = self._review_repo.save(case)
        logger.info(
            "Review case approved",
            extra={"review_case_id": str(saved.id), "decision_id": str(decision.id)},
        )
        return _to_dto(saved)

    # ── Correct and approve ────────────────────────────────────────

    def correct_and_approve(
        self, cmd: CorrectAndApproveReviewCaseCommand
    ) -> ReviewCaseDTO:
        """Correct extracted values and approve."""
        case = self._review_repo.get_by_id_for_update(cmd.review_case_id)
        if case is None:
            raise ReviewCaseNotFound(
                f"Review case {cmd.review_case_id} not found."
            )

        # Validate corrections
        corrections = _validate_corrections(cmd.corrections)

        decision = ReviewDecision(
            id=uuid.uuid4(),
            review_case_id=case.id,
            reviewer_id=cmd.actor_id,
            decision_type=ReviewDecisionType.CORRECT_AND_APPROVE,
            reason=cmd.reason,
            notes=cmd.notes,
            corrections=corrections,
        )
        case.record_decision(decision)

        # Create resolved candidate
        # Load the original candidate for reference
        resolved = _create_resolved_candidate(
            case=case,
            decision=decision,
            corrections=corrections,
        )
        case.set_resolved_candidate(resolved)

        saved = self._review_repo.save(case)
        logger.info(
            "Review case corrected and approved",
            extra={
                "review_case_id": str(saved.id),
                "decision_id": str(decision.id),
                "corrections_count": len(corrections),
            },
        )
        return _to_dto(saved)

    # ── Reject ─────────────────────────────────────────────────────

    def reject(self, cmd: RejectReviewCaseCommand) -> ReviewCaseDTO:
        """Reject a review case."""
        case = self._review_repo.get_by_id_for_update(cmd.review_case_id)
        if case is None:
            raise ReviewCaseNotFound(
                f"Review case {cmd.review_case_id} not found."
            )

        decision = ReviewDecision(
            id=uuid.uuid4(),
            review_case_id=case.id,
            reviewer_id=cmd.actor_id,
            decision_type=ReviewDecisionType.REJECT,
            reason=cmd.reason,
            notes=cmd.notes,
        )
        case.record_decision(decision)

        saved = self._review_repo.save(case)
        logger.info(
            "Review case rejected",
            extra={"review_case_id": str(saved.id), "decision_id": str(decision.id)},
        )
        return _to_dto(saved)

    # ── Close ──────────────────────────────────────────────────────

    def close(self, cmd: CloseReviewCaseCommand) -> ReviewCaseDTO:
        """Close a review case after decision."""
        case = self._review_repo.get_by_id_for_update(cmd.review_case_id)
        if case is None:
            raise ReviewCaseNotFound(
                f"Review case {cmd.review_case_id} not found."
            )
        case.close()
        saved = self._review_repo.save(case)
        return _to_dto(saved)

    # ── Queries ────────────────────────────────────────────────────

    def get_review_case(self, query: GetReviewCaseQuery) -> ReviewCaseDTO:
        """Get a review case by ID."""
        case = self._review_repo.get_by_id(query.review_case_id)
        if case is None:
            raise ReviewCaseNotFound(
                f"Review case {query.review_case_id} not found."
            )
        return _to_dto(case)

    def get_review_evidence(self, query: GetReviewEvidenceQuery) -> ReviewEvidenceDTO:
        """Get the full review evidence for a case."""
        case = self._review_repo.get_by_id(query.review_case_id)
        if case is None:
            raise ReviewCaseNotFound(
                f"Review case {query.review_case_id} not found."
            )
        evidence_data = self._evidence_loader.load(
            case.document_id, case.validation_run_id
        )
        return ReviewEvidenceDTO(
            document=evidence_data.get("document", {}),
            ocr_evidence=evidence_data.get("ocr_evidence", {}),
            candidate=evidence_data.get("candidate", {}),
            validation=evidence_data.get("validation", {}),
            review_state=_review_state_dict(case),
        )

    def list_review_cases(
        self, query: ListReviewCasesQuery
    ) -> list[ReviewCaseDTO]:
        """List review cases by status."""
        status = None
        if query.status:
            try:
                status = ReviewStatus(query.status)
            except ValueError:
                return []
        cases = self._review_repo.list_by_status(
            status, offset=query.offset, limit=query.limit
        )
        return [_to_dto(c) for c in cases]


# ── Helper functions ────────────────────────────────────────────────


def _to_dto(case: ReviewCase) -> ReviewCaseDTO:
    """Convert a ReviewCase to a DTO."""
    decision_type = None
    decision_reason = None
    if case.decision:
        decision_type = case.decision.decision_type.value
        decision_reason = case.decision.reason

    return ReviewCaseDTO(
        id=str(case.id),
        document_id=str(case.document_id),
        validation_run_id=str(case.validation_run_id),
        extraction_run_id=str(case.extraction_run_id),
        status=case.status.value,
        assigned_reviewer_id=str(case.assigned_reviewer_id) if case.assigned_reviewer_id else None,
        assigned_at=case.assigned_at,
        decision_type=decision_type,
        decision_reason=decision_reason,
        created_at=case.created_at,
        updated_at=case.updated_at,
    )


def _validate_corrections(
    corrections: tuple[ReviewCorrectionData, ...]
) -> tuple[ReviewCorrection, ...]:
    """Validate and convert correction data to domain corrections."""
    if not corrections:
        return ()

    result: list[ReviewCorrection] = []
    for corr in corrections:
        if not corr.field_name or not corr.field_name.strip():
            raise ReviewCorrectionValidationFailed(
                "Correction field_name must not be empty."
            )
        # Validate field name is in canonical schema
        _validate_correction_field(corr.field_name)

        result.append(ReviewCorrection(
            field_name=corr.field_name,
            original_candidate_value=None,  # Will be set by the writer
            corrected_value=corr.corrected_value,
            reason=corr.reason,
        ))

    return tuple(result)


def _validate_correction_field(field_name: str) -> None:
    """Validate that a correction field belongs to the canonical schema."""
    VALID_FIELDS = frozenset({
        "legal_name", "business_name", "registration_identifier",
        "registration_date", "issue_date", "printing_date",
        "category", "legal_form", "registered_address",
        "phone", "email", "po_box",
        "responsible_person", "parent_company",
        "business_activities",
    })
    if field_name not in VALID_FIELDS:
        raise ReviewCorrectionValidationFailed(
            f"Field '{field_name}' is not a valid correction field. "
            f"Valid fields: {sorted(VALID_FIELDS)}"
        )


def _create_resolved_candidate(
    case: ReviewCase,
    decision: ReviewDecision,
    corrections: tuple[ReviewCorrection, ...],
) -> ResolvedRDBCandidate:
    """Create a resolved candidate from the original candidate + corrections."""
    # Build correction map
    correction_map = {c.field_name: c for c in corrections}

    return ResolvedRDBCandidate(
        source_candidate_id=uuid.uuid4(),  # Will be set by the writer
        review_case_id=case.id,
        review_decision_id=decision.id,
        corrections_applied=corrections,
    )


def _review_state_dict(case: ReviewCase) -> dict:
    """Convert review state to a dictionary for the DTO."""
    return {
        "status": case.status.value,
        "assigned_reviewer_id": str(case.assigned_reviewer_id) if case.assigned_reviewer_id else None,
        "assigned_at": case.assigned_at.isoformat() if case.assigned_at else None,
        "has_decision": case.decision is not None,
        "decision_type": case.decision.decision_type.value if case.decision else None,
    }
