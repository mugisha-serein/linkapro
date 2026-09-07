"""Business Current Status Verification — Application layer.

This handler orchestrates authoritative business-status verification.

Entry condition: the business must have a registration_identifier
from verified RDB data (Increment 40/41).

The handler MUST NOT:
- create ACTIVE/INACTIVE/DEREGISTERED by assumption
- call RDB unless the port is configured
- infer status from unavailability
- update status from UNAVAILABLE/FAILED outcomes
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from domain.shared.utils import utc_now
from domain.vendors.status import (
    AuthoritativeBusinessStatus,
    StatusVerificationCase,
    StatusVerificationCaseStatus,
    StatusVerificationEvidence,
    StatusVerificationOutcome,
)

logger = logging.getLogger(__name__)

SYSTEM_ACTOR_ID = uuid.UUID("00000000-0000-0000-0000-000000000000")


# ── Ports ──────────────────────────────────────────────────────────


class AuthoritativeBusinessStatusPort(Protocol):
    """Port for authoritative business status lookup."""

    def get_current_status(
        self,
        registration_identifier: str,
        legal_name: str | None = None,
        context: dict | None = None,
    ) -> BusinessStatusResult: ...

    @property
    def is_configured(self) -> bool: ...


@dataclass(frozen=True)
class BusinessStatusResult:
    """Provider-neutral result from the authoritative status source."""

    outcome: StatusVerificationOutcome
    authoritative_status: AuthoritativeBusinessStatus | None = None
    provider: str = ""
    provider_reference: str = ""
    matched_registration_identifier: str | None = None
    matched_legal_name: str | None = None
    response_hash: str = ""
    adapter_version: str = ""
    error_code: str | None = None
    error_message: str | None = None
    metadata: dict | None = None


class BusinessRegistrationIdentityLoader(Protocol):
    """Load the trusted registration identity for a business."""

    def load(self, business_id: uuid.UUID) -> dict | None: ...


class StatusVerificationRepository(Protocol):
    """Persist status verification cases and evidence."""

    def save(self, case: StatusVerificationCase) -> StatusVerificationCase: ...

    def get_by_id(self, case_id: uuid.UUID) -> StatusVerificationCase | None: ...

    def get_current_for_business(
        self, business_id: uuid.UUID
    ) -> StatusVerificationCase | None: ...

    def get_latest_verified_for_business(
        self, business_id: uuid.UUID
    ) -> StatusVerificationEvidence | None: ...


class StatusEvidenceWriter(Protocol):
    """Persist immutable status verification evidence."""

    def save(self, evidence: StatusVerificationEvidence) -> None: ...


class StatusChangeWriter(Protocol):
    """Persist immutable status change records."""

    def save(self, record) -> None: ...


class BusinessStatusProjectionUpdater(Protocol):
    """Update the current status projection on the business profile."""

    def update_status(
        self,
        business_id: uuid.UUID,
        status: AuthoritativeBusinessStatus | None,
        evidence_id: uuid.UUID,
        checked_at: datetime | None = None,
    ) -> None: ...


class StatusVerificationAuthorizationService(Protocol):
    """Authorization for status verification."""

    def is_authorized_for_status_check(self, actor_id: uuid.UUID) -> bool: ...


# ── Commands ────────────────────────────────────────────────────────


@dataclass(frozen=True)
class RequestBusinessStatusVerificationCommand:
    """Request authoritative business status verification."""

    business_id: uuid.UUID
    actor_id: uuid.UUID


@dataclass(frozen=True)
class RetryBusinessStatusVerificationCommand:
    """Retry after a technical failure."""

    business_id: uuid.UUID
    verification_case_id: uuid.UUID
    actor_id: uuid.UUID


@dataclass(frozen=True)
class GetBusinessCurrentStatusQuery:
    """Query current business status."""

    business_id: uuid.UUID
    actor_id: uuid.UUID


@dataclass(frozen=True)
class GetBusinessStatusHistoryQuery:
    """Query status check history."""

    business_id: uuid.UUID
    actor_id: uuid.UUID
    offset: int = 0
    limit: int = 20


# ── DTOs ────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class StatusVerificationCaseDTO:
    """DTO for a status verification case."""

    id: str
    business_id: str
    status: str
    verification_outcome: str | None
    authoritative_status: str | None
    is_fresh: bool
    checked_at: datetime | None
    created_at: datetime


@dataclass(frozen=True)
class BusinessCurrentStatusDTO:
    """DTO for current business status."""

    business_id: str
    current_status: str  # authoritative status or UNKNOWN
    verification_outcome: str | None
    last_verified_at: datetime | None
    is_fresh: bool
    provider: str | None
    registration_identifier: str | None


@dataclass(frozen=True)
class StatusHistoryEntryDTO:
    """DTO for a single status history entry."""

    id: str
    checked_at: datetime | None
    outcome: str
    authoritative_status: str | None
    provider: str
    registration_identifier: str | None


# ── Handler ─────────────────────────────────────────────────────────


class BusinessStatusVerificationHandler:
    """Application handler for business current-status verification.

    Entry condition: business must have a registration_identifier.

    The handler MUST NOT:
    - produce ACTIVE/INACTIVE/DEREGISTERED by assumption
    - update status from UNAVAILABLE/FAILED
    - infer status from unavailability
    """

    def __init__(
        self,
        status_port: AuthoritativeBusinessStatusPort,
        identity_loader: BusinessRegistrationIdentityLoader,
        verification_repo: StatusVerificationRepository,
        evidence_writer: StatusEvidenceWriter,
        status_change_writer: StatusChangeWriter,
        projection_updater: BusinessStatusProjectionUpdater,
        auth_service: StatusVerificationAuthorizationService,
    ) -> None:
        self._status_port = status_port
        self._identity_loader = identity_loader
        self._verification_repo = verification_repo
        self._evidence_writer = evidence_writer
        self._change_writer = status_change_writer
        self._projection = projection_updater
        self._auth = auth_service

    def request_status_verification(
        self, cmd: RequestBusinessStatusVerificationCommand
    ) -> StatusVerificationCaseDTO:
        """Request authoritative business status verification."""
        # 1. Authorization
        if not self._auth.is_authorized_for_status_check(cmd.actor_id):
            from domain.documents.errors import ReviewerNotAuthorized
            raise ReviewerNotAuthorized(
                "Actor is not authorized for status verification."
            )

        # 2. Configuration guard
        if not self._status_port.is_configured:
            from domain.documents.errors import VerificationNotConfigured
            raise VerificationNotConfigured(
                "No authoritative business status source is configured."
            )

        # 3. Load trusted registration identity
        identity = self._identity_loader.load(cmd.business_id)
        if identity is None:
            from domain.documents.errors import DocumentNotFoundError
            raise DocumentNotFoundError(
                f"Business {cmd.business_id} not found."
            )

        reg_id = identity.get("registration_identifier")
        if not reg_id:
            from domain.documents.errors import PromotionNotEligible
            raise PromotionNotEligible(
                "Business has no verified registration identifier. "
                "Complete RDB verification and promotion first."
            )

        # 4. Idempotency — check for fresh existing result
        existing = self._verification_repo.get_current_for_business(cmd.business_id)
        if existing is not None and existing.is_terminal and existing.evidence:
            from domain.vendors.status import DEFAULT_FRESHNESS_POLICY
            if (
                existing.evidence.checked_at
                and DEFAULT_FRESHNESS_POLICY.is_fresh(existing.evidence.checked_at)
            ):
                return _to_dto(existing)

        # 5. Create verification case
        case = StatusVerificationCase(
            id=uuid.uuid4(),
            business_id=cmd.business_id,
            registration_identifier=reg_id,
        )
        case.submit()

        # 6. Transition to PROCESSING
        case.start_processing()
        saved = self._verification_repo.save(case)

        # 7. Call authoritative status port
        try:
            result = self._status_port.get_current_status(
                registration_identifier=reg_id,
                legal_name=identity.get("legal_name"),
                context={"business_id": str(cmd.business_id)},
            )
        except Exception as exc:
            case.fail("ADAPTER_ERROR", str(exc))
            self._verification_repo.save(case)
            raise

        # 8. Create immutable evidence
        evidence = StatusVerificationEvidence(
            id=uuid.uuid4(),
            verification_case_id=saved.id,
            business_id=cmd.business_id,
            provider=result.provider,
            provider_reference=result.provider_reference,
            checked_at=utc_now(),
            outcome=result.outcome,
            authoritative_status=result.authoritative_status,
            registration_identifier=result.matched_registration_identifier or reg_id,
            matched_legal_name=result.matched_legal_name,
            response_hash=result.response_hash,
            adapter_version=result.adapter_version,
            error_code=result.error_code,
            error_message=result.error_message,
            metadata=result.metadata,
        )

        # 9. Persist evidence, then complete case
        self._evidence_writer.save(evidence)
        case.complete(evidence)
        saved = self._verification_repo.save(case)

        # 10. Update status projection ONLY from successful verification
        if (
            result.outcome == StatusVerificationOutcome.VERIFIED
            and result.authoritative_status is not None
        ):
            # Load previous status for change record
            prev = self._verification_repo.get_latest_verified_for_business(
                cmd.business_id
            )
            old_status = prev.authoritative_status if prev else None

            # Update projection
            self._projection.update_status(
                business_id=cmd.business_id,
                status=result.authoritative_status,
                evidence_id=evidence.id,
                checked_at=evidence.checked_at,
            )

            # Record status change if status actually changed
            if old_status != result.authoritative_status:
                from domain.vendors.status import StatusChangeRecord
                change = StatusChangeRecord(
                    id=uuid.uuid4(),
                    business_id=cmd.business_id,
                    old_status=old_status,
                    new_status=result.authoritative_status,
                    evidence_id=evidence.id,
                    verification_case_id=saved.id,
                    checked_at=evidence.checked_at,
                )
                self._change_writer.save(change)

        logger.info(
            "Business status verification completed",
            extra={
                "business_id": str(cmd.business_id),
                "outcome": result.outcome.value,
                "status": result.authoritative_status.value
                if result.authoritative_status
                else None,
            },
        )
        return _to_dto(saved)

    def get_current_status(
        self, query: GetBusinessCurrentStatusQuery
    ) -> BusinessCurrentStatusDTO:
        """Get the current business status."""
        identity = self._identity_loader.load(query.business_id)
        if identity is None:
            from domain.documents.errors import DocumentNotFoundError
            raise DocumentNotFoundError(
                f"Business {query.business_id} not found."
            )

        case = self._verification_repo.get_current_for_business(query.business_id)
        if case is None or case.evidence is None:
            return BusinessCurrentStatusDTO(
                business_id=str(query.business_id),
                current_status=AuthoritativeBusinessStatus.UNKNOWN.value,
                verification_outcome=None,
                last_verified_at=None,
                is_fresh=False,
                provider=None,
                registration_identifier=identity.get("registration_identifier"),
            )

        from domain.vendors.status import DEFAULT_FRESHNESS_POLICY
        is_fresh = (
            case.evidence.checked_at is not None
            and DEFAULT_FRESHNESS_POLICY.is_fresh(case.evidence.checked_at)
        )

        status_value = (
            case.evidence.authoritative_status.value
            if case.evidence.authoritative_status
            else AuthoritativeBusinessStatus.UNKNOWN.value
        )

        return BusinessCurrentStatusDTO(
            business_id=str(query.business_id),
            current_status=status_value,
            verification_outcome=case.evidence.outcome.value,
            last_verified_at=case.evidence.checked_at,
            is_fresh=is_fresh,
            provider=case.evidence.provider,
            registration_identifier=identity.get("registration_identifier"),
        )


# ── Helpers ─────────────────────────────────────────────────────────


def _to_dto(case: StatusVerificationCase) -> StatusVerificationCaseDTO:
    from domain.vendors.status import DEFAULT_FRESHNESS_POLICY

    is_fresh = False
    checked_at = None
    if case.evidence and case.evidence.checked_at:
        checked_at = case.evidence.checked_at
        is_fresh = DEFAULT_FRESHNESS_POLICY.is_fresh(checked_at)

    return StatusVerificationCaseDTO(
        id=str(case.id),
        business_id=str(case.business_id),
        status=case.status.value,
        verification_outcome=case.verification_outcome.value
        if case.verification_outcome
        else None,
        authoritative_status=case.business_outcome.value
        if case.business_outcome
        else None,
        is_fresh=is_fresh,
        checked_at=checked_at,
        created_at=case.created_at,
    )
