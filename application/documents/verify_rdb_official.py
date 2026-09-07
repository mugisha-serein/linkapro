"""Official RDB Verification — Application commands, handler, port, DTOs.

This module orchestrates official RDB verification:
1. Load the exact resolved candidate for the document
2. Create/claim a verification attempt
3. Invoke the RDBOfficialVerificationPort
4. Persist immutable verification evidence
5. Return verification outcome

The handler MUST NOT produce VERIFIED without a real authoritative response
from the official RDB verification mechanism.
"""

from __future__ import annotations

import logging
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Protocol

from domain.documents.errors import (
    DocumentNotFoundError,
    VerificationAlreadyCompleted,
    VerificationNotConfigured,
)
from domain.documents.verification import (
    RDBVerificationCase,
    RDBVerificationCaseStatus,
    RDBVerificationEvidence,
    RDBVerificationOutcome,
)
from domain.shared.utils import utc_now

logger = logging.getLogger(__name__)

SYSTEM_ACTOR_ID = uuid.UUID("00000000-0000-0000-0000-000000000000")


# ── Ports ──────────────────────────────────────────────────────────


class RDBOfficialVerificationPort(Protocol):
    """Port for official RDB verification — the authoritative external mechanism.

    Implementations:
    - AvailableRDBVerificationAdapter — when an authorized RDB API exists
    - UnavailableRDBVerificationAdapter — when no mechanism is configured
    - MockRDBVerificationAdapter — for testing only
    """

    def verify(
        self,
        registration_identifier: str | None,
        legal_name: str | None,
        certificate_family: str | None,
        verification_context: dict | None = None,
    ) -> RDBVerificationResult: ...

    @property
    def is_configured(self) -> bool: ...


@dataclass(frozen=True)
class RDBVerificationResult:
    """Provider-neutral result from the official RDB verification mechanism."""

    outcome: RDBVerificationOutcome
    provider: str = ""
    provider_reference: str = ""
    matched_registration_identifier: str | None = None
    matched_legal_name: str | None = None
    response_hash: str = ""
    adapter_version: str = ""
    error_code: str | None = None
    error_message: str | None = None
    metadata: dict | None = None


class VerificationCaseRepository(Protocol):
    """Port for VerificationCase persistence."""

    def get_by_id(self, verification_case_id: uuid.UUID) -> RDBVerificationCase | None: ...

    def get_current_for_document(
        self, document_id: uuid.UUID
    ) -> RDBVerificationCase | None: ...

    def get_by_id_for_update(
        self, verification_case_id: uuid.UUID
    ) -> RDBVerificationCase | None: ...

    def save(self, case: RDBVerificationCase) -> RDBVerificationCase: ...


class VerificationEvidenceWriter(Protocol):
    """Port for persisting immutable verification evidence."""

    def save(self, evidence: RDBVerificationEvidence) -> None: ...


class ResolvedCandidateLoader(Protocol):
    """Port for loading the resolved candidate to verify."""

    def load(self, review_case_id: uuid.UUID) -> dict | None: ...


class VerificationAuthorizationService(Protocol):
    """Port for verification authorization checks."""

    def is_authorized_for_verification(self, actor_id: uuid.UUID) -> bool: ...


# ── Commands ────────────────────────────────────────────────────────


@dataclass(frozen=True)
class RequestOfficialRDBVerificationCommand:
    """Request official RDB verification for a validated document."""

    document_id: uuid.UUID
    review_case_id: uuid.UUID
    resolved_candidate_id: uuid.UUID
    actor_id: uuid.UUID


@dataclass(frozen=True)
class RetryRDBVerificationCommand:
    """Retry official RDB verification after a technical failure."""

    document_id: uuid.UUID
    verification_case_id: uuid.UUID
    actor_id: uuid.UUID


@dataclass(frozen=True)
class GetVerificationCaseQuery:
    """Query a verification case."""

    verification_case_id: uuid.UUID
    actor_id: uuid.UUID


@dataclass(frozen=True)
class GetDocumentVerificationQuery:
    """Get the current verification state for a document."""

    document_id: uuid.UUID
    actor_id: uuid.UUID


# ── DTOs ────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class VerificationCaseDTO:
    """Application-safe DTO for a verification case."""

    id: str
    document_id: str
    review_case_id: str
    status: str
    business_outcome: str | None
    is_verified: bool
    submitted_at: datetime | None
    completed_at: datetime | None
    created_at: datetime


@dataclass(frozen=True)
class VerificationEvidenceDTO:
    """Application-safe DTO for verification evidence."""

    id: str
    verification_case_id: str
    provider: str
    provider_reference: str
    outcome: str
    matched_registration_identifier: str | None
    matched_legal_name: str | None
    adapter_version: str
    verification_timestamp: datetime | None
    created_at: datetime


# ── Handler ─────────────────────────────────────────────────────────


class OfficialRDBVerificationHandler:
    """Application handler for official RDB verification.

    Enforces:
    - authorization
    - verification is only possible when the official mechanism is configured
    - VERIFIED outcome can ONLY come from the official verification port
    - candidate lineage is preserved
    - evidence is immutable
    - idempotency
    - concurrency protection
    - no business-profile mutation
    """

    def __init__(
        self,
        document_repo,
        verification_repo: VerificationCaseRepository,
        evidence_writer: VerificationEvidenceWriter,
        verification_port: RDBOfficialVerificationPort,
        resolved_candidate_loader: ResolvedCandidateLoader,
        auth_service: VerificationAuthorizationService,
    ) -> None:
        self._document_repo = document_repo
        self._verification_repo = verification_repo
        self._evidence_writer = evidence_writer
        self._verification_port = verification_port
        self._candidate_loader = resolved_candidate_loader
        self._auth = auth_service

    def request_verification(
        self, cmd: RequestOfficialRDBVerificationCommand
    ) -> VerificationCaseDTO:
        """Request official RDB verification for a validated document."""
        # 1. Authorization
        if not self._auth.is_authorized_for_verification(cmd.actor_id):
            from domain.documents.errors import ReviewerNotAuthorized
            raise ReviewerNotAuthorized(
                "Actor is not authorized for official verification."
            )

        # 2. Configuration guard
        if not self._verification_port.is_configured:
            raise VerificationNotConfigured(
                "Official RDB verification mechanism is not configured."
            )

        # 3. Load document
        document = self._document_repo.get_by_id(cmd.document_id)
        if document is None:
            raise DocumentNotFoundError(
                f"Document {cmd.document_id} not found."
            )

        # 4. Idempotency — check for existing active case
        existing = self._verification_repo.get_current_for_document(cmd.document_id)
        if existing is not None and not existing.is_terminal:
            return _to_dto(existing)

        # 5. Load resolved candidate
        candidate_data = self._candidate_loader.load(cmd.review_case_id)
        if candidate_data is None:
            raise DocumentNotFoundError(
                f"Resolved candidate for review case {cmd.review_case_id} not found."
            )

        # 6. Create verification case
        case = RDBVerificationCase(
            id=uuid.uuid4(),
            document_id=cmd.document_id,
            review_case_id=cmd.review_case_id,
            validation_run_id=candidate_data.get("validation_run_id", uuid.uuid4()),
            extraction_run_id=candidate_data.get("extraction_run_id", uuid.uuid4()),
            resolved_candidate_id=cmd.resolved_candidate_id,
        )

        # 7. Transition to SUBMITTED
        case.submit()
        saved = self._verification_repo.save(case)

        # 8. Invoke official verification port
        try:
            result = self._verification_port.verify(
                registration_identifier=candidate_data.get("registration_identifier"),
                legal_name=candidate_data.get("legal_name"),
                certificate_family=candidate_data.get("certificate_family"),
                verification_context={
                    "document_id": str(cmd.document_id),
                    "verification_case_id": str(saved.id),
                },
            )
        except Exception as exc:
            case.fail("ADAPTER_ERROR", str(exc))
            self._verification_repo.save(case)
            raise

        # 9. Transition to PROCESSING
        case.start_processing()
        saved = self._verification_repo.save(case)

        # 10. Create immutable evidence
        evidence = RDBVerificationEvidence(
            id=uuid.uuid4(),
            verification_case_id=saved.id,
            provider=result.provider,
            provider_reference=result.provider_reference,
            verification_timestamp=utc_now(),
            outcome=result.outcome,
            matched_registration_identifier=result.matched_registration_identifier,
            matched_legal_name=result.matched_legal_name,
            response_hash=result.response_hash,
            adapter_version=result.adapter_version,
            error_code=result.error_code,
            error_message=result.error_message,
            metadata=result.metadata,
        )

        # 11. Persist evidence, then complete case
        self._evidence_writer.save(evidence)
        case.complete(evidence)
        saved = self._verification_repo.save(case)

        logger.info(
            "Official RDB verification completed",
            extra={
                "verification_case_id": str(saved.id),
                "document_id": str(cmd.document_id),
                "outcome": result.outcome.value,
            },
        )
        return _to_dto(saved)

    def retry_verification(
        self, cmd: RetryRDBVerificationCommand
    ) -> VerificationCaseDTO:
        """Retry verification after a technical failure."""
        if not self._auth.is_authorized_for_verification(cmd.actor_id):
            from domain.documents.errors import ReviewerNotAuthorized
            raise ReviewerNotAuthorized(
                "Actor is not authorized for official verification."
            )

        if not self._verification_port.is_configured:
            raise VerificationNotConfigured(
                "Official RDB verification mechanism is not configured."
            )

        case = self._verification_repo.get_by_id_for_update(cmd.verification_case_id)
        if case is None:
            from domain.documents.errors import DocumentNotFoundError
            raise DocumentNotFoundError(
                f"Verification case {cmd.verification_case_id} not found."
            )

        if case.is_verified:
            return _to_dto(case)

        if case.status != RDBVerificationCaseStatus.FAILED:
            from domain.documents.errors import InvalidVerificationTransition
            raise InvalidVerificationTransition(
                f"Cannot retry from status {case.status.value!r}."
            )

        # Load candidate again
        candidate_data = self._candidate_loader.load(case.review_case_id)
        if candidate_data is None:
            raise DocumentNotFoundError(
                f"Resolved candidate not found for retry."
            )

        # Create a new verification case for the retry
        new_case = RDBVerificationCase(
            id=uuid.uuid4(),
            document_id=case.document_id,
            review_case_id=case.review_case_id,
            validation_run_id=case.validation_run_id,
            extraction_run_id=case.extraction_run_id,
            resolved_candidate_id=case.resolved_candidate_id,
        )
        new_case.submit()
        saved = self._verification_repo.save(new_case)

        # Invoke verification
        try:
            result = self._verification_port.verify(
                registration_identifier=candidate_data.get("registration_identifier"),
                legal_name=candidate_data.get("legal_name"),
                certificate_family=candidate_data.get("certificate_family"),
                verification_context={
                    "document_id": str(case.document_id),
                    "verification_case_id": str(saved.id),
                },
            )
        except Exception as exc:
            new_case.fail("ADAPTER_ERROR", str(exc))
            self._verification_repo.save(new_case)
            raise

        evidence = RDBVerificationEvidence(
            id=uuid.uuid4(),
            verification_case_id=saved.id,
            provider=result.provider,
            provider_reference=result.provider_reference,
            verification_timestamp=utc_now(),
            outcome=result.outcome,
            matched_registration_identifier=result.matched_registration_identifier,
            matched_legal_name=result.matched_legal_name,
            response_hash=result.response_hash,
            adapter_version=result.adapter_version,
            error_code=result.error_code,
            error_message=result.error_message,
            metadata=result.metadata,
        )

        self._evidence_writer.save(evidence)
        new_case.complete(evidence)
        saved = self._verification_repo.save(new_case)

        return _to_dto(saved)

    def get_verification_case(
        self, query: GetVerificationCaseQuery
    ) -> VerificationCaseDTO:
        """Get a verification case by ID."""
        case = self._verification_repo.get_by_id(query.verification_case_id)
        if case is None:
            from domain.documents.errors import DocumentNotFoundError
            raise DocumentNotFoundError(
                f"Verification case {query.verification_case_id} not found."
            )
        return _to_dto(case)

    def get_document_verification(
        self, query: GetDocumentVerificationQuery
    ) -> VerificationCaseDTO | None:
        """Get the current verification state for a document."""
        case = self._verification_repo.get_current_for_document(query.document_id)
        if case is None:
            return None
        return _to_dto(case)


# ── Helpers ─────────────────────────────────────────────────────────


def _to_dto(case: RDBVerificationCase) -> VerificationCaseDTO:
    """Convert a VerificationCase to a DTO."""
    return VerificationCaseDTO(
        id=str(case.id),
        document_id=str(case.document_id),
        review_case_id=str(case.review_case_id),
        status=case.status.value,
        business_outcome=case.business_outcome.value if case.business_outcome else None,
        is_verified=case.is_verified,
        submitted_at=case.submitted_at,
        completed_at=case.completed_at,
        created_at=case.created_at,
    )
