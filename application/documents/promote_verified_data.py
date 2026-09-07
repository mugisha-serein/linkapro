"""Business Profile Promotion from Verified Data — Application layer.

This handler orchestrates promotion of authoritative verified RDB data
into the business profile.

Entry condition: verification evidence with outcome == VERIFIED must exist.

The handler MUST NOT:
- create VERIFIED evidence
- call RDB
- infer official verification
- promote from VALIDATED/REVIEWED/APPROVED
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from domain.documents.errors import (
    DocumentNotFoundError,
    NoEligibleVerifiedEvidence,
    PromotionAlreadyApplied,
    PromotionConflict,
    PromotionNotEligible,
    ReviewerNotAuthorized,
)
from domain.documents.promotion import (
    DataSource,
    FieldPromotionPolicy,
    FieldPromotionRecord,
    Promotion,
    PromotionRecord,
    PromotionStatus,
    VerifiedRegistrationIdentity,
    evaluate_promotion,
)
from domain.documents.verification import RDBVerificationOutcome
from domain.shared.utils import utc_now

logger = logging.getLogger(__name__)

SYSTEM_ACTOR_ID = uuid.UUID("00000000-0000-0000-0000-000000000000")


# ── Ports ──────────────────────────────────────────────────────────


class VerifiedEvidenceLoader(Protocol):
    """Load VERIFIED evidence for a document."""

    def load_verified(self, document_id: uuid.UUID) -> dict | None: ...


class BusinessProfileLoader(Protocol):
    """Load current business profile for comparison."""

    def load(self, business_id: uuid.UUID) -> dict | None: ...


class BusinessProfileUpdater(Protocol):
    """Update business profile with promoted verified data."""

    def update_fields(
        self, business_id: uuid.UUID, updates: dict[str, str | None]
    ) -> None: ...


class PromotionRepository(Protocol):
    """Persist promotion records."""

    def save(self, promotion: Promotion) -> Promotion: ...

    def get_by_id(self, promotion_id: uuid.UUID) -> Promotion | None: ...

    def get_by_evidence(self, evidence_id: uuid.UUID) -> Promotion | None: ...

    def get_by_business_and_evidence(
        self, business_id: uuid.UUID, evidence_id: uuid.UUID
    ) -> Promotion | None: ...


class PromotionAuthorizationService(Protocol):
    """Authorization for promotion operations."""

    def is_authorized_for_promotion(self, actor_id: uuid.UUID) -> bool: ...


# ── Commands ────────────────────────────────────────────────────────


@dataclass(frozen=True)
class PromoteVerifiedRDBDataCommand:
    """Request promotion of verified RDB data to business profile."""

    business_id: uuid.UUID
    document_id: uuid.UUID
    verification_evidence_id: uuid.UUID
    actor_id: uuid.UUID


@dataclass(frozen=True)
class GetVerifiedPromotionStatusQuery:
    """Query the promotion status for a business + evidence."""

    business_id: uuid.UUID
    verification_evidence_id: uuid.UUID
    actor_id: uuid.UUID


@dataclass(frozen=True)
class GetBusinessVerificationProvenanceQuery:
    """Query the verification provenance for a business."""

    business_id: uuid.UUID
    actor_id: uuid.UUID


# ── DTOs ────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class PromotionDTO:
    """Application-safe DTO for a promotion record."""

    id: str
    business_id: str
    document_id: str
    status: str
    fields_promoted: tuple[str, ...]
    conflict_details: str | None
    promoted_at: datetime
    policy_version: str


@dataclass(frozen=True)
class BusinessVerificationProvenanceDTO:
    """DTO showing how business registration identity was established."""

    registration_identifier: str | None = None
    legal_name: str | None = None
    legal_form: str | None = None
    registered_address: str | None = None
    registration_identity_verified: bool = False
    verified_at: datetime | None = None
    verification_evidence_id: str | None = None
    verification_case_id: str | None = None
    document_id: str | None = None
    source: str | None = None


# ── Handler ─────────────────────────────────────────────────────────


class PromoteVerifiedRDBDataHandler:
    """Application handler for promoting verified RDB data to business profile.

    Entry condition: VERIFIED evidence must exist from Increment 40.

    The handler MUST NOT create VERIFIED.  It consumes only existing
    VERIFIED evidence.
    """

    def __init__(
        self,
        evidence_loader: VerifiedEvidenceLoader,
        business_loader: BusinessProfileLoader,
        business_updater: BusinessProfileUpdater,
        promotion_repo: PromotionRepository,
        verification_repo,
        auth_service: PromotionAuthorizationService,
    ) -> None:
        self._evidence_loader = evidence_loader
        self._business_loader = business_loader
        self._business_updater = business_updater
        self._promotion_repo = promotion_repo
        self._verification_repo = verification_repo
        self._auth = auth_service

    def promote(self, cmd: PromoteVerifiedRDBDataCommand) -> PromotionDTO:
        """Promote verified RDB data to business profile."""
        # 1. Authorization
        if not self._auth.is_authorized_for_promotion(cmd.actor_id):
            raise ReviewerNotAuthorized(
                "Actor is not authorized for data promotion."
            )

        # 2. Load VERIFIED evidence
        evidence_data = self._evidence_loader.load_verified(cmd.document_id)
        if evidence_data is None:
            raise NoEligibleVerifiedEvidence(
                f"No verified evidence found for document {cmd.document_id}."
            )

        # 3. Verify evidence outcome is VERIFIED
        outcome = evidence_data.get("outcome")
        if outcome != RDBVerificationOutcome.VERIFIED.value:
            raise PromotionNotEligible(
                f"Verification outcome is '{outcome}', not 'verified'. "
                f"Only VERIFIED evidence is eligible for promotion."
            )

        # 4. Idempotency — check for existing promotion
        evidence_id = uuid.UUID(evidence_data["id"])
        existing = self._promotion_repo.get_by_business_and_evidence(
            cmd.business_id, evidence_id
        )
        if existing is not None and existing.is_terminal:
            return _to_dto(existing)

        # 5. Load business profile
        profile = self._business_loader.load(cmd.business_id)
        if profile is None:
            raise DocumentNotFoundError(
                f"Business {cmd.business_id} not found."
            )

        # 6. Evaluate promotion policy
        verified_data = {
            "registration_identifier": evidence_data.get("matched_registration_identifier"),
            "legal_name": evidence_data.get("matched_legal_name"),
            "legal_form": evidence_data.get("legal_form"),
            "registered_address": evidence_data.get("registered_address"),
            "phone": evidence_data.get("phone"),
            "email": evidence_data.get("email"),
            "po_box": evidence_data.get("po_box"),
        }

        # Clean None values
        verified_data = {k: v for k, v in verified_data.items() if v is not None}

        field_records, conflicts = evaluate_promotion(verified_data, profile)

        # 7. Create promotion
        promotion = Promotion(
            id=uuid.uuid4(),
            business_id=cmd.business_id,
            document_id=cmd.document_id,
            verification_case_id=uuid.UUID(
                evidence_data.get("verification_case_id", str(uuid.uuid4()))
            ),
            verification_evidence_id=evidence_id,
            resolved_candidate_id=uuid.UUID(
                evidence_data.get("resolved_candidate_id", str(uuid.uuid4()))
            ),
            promoted_by=cmd.actor_id,
        )

        # 8. Handle conflicts
        if conflicts:
            promotion.reject("; ".join(conflicts))
            saved = self._promotion_repo.save(promotion)
            logger.warning(
                "Promotion rejected due to conflicts",
                extra={
                    "promotion_id": str(saved.id),
                    "business_id": str(cmd.business_id),
                    "conflicts": conflicts,
                },
            )
            return _to_dto(saved)

        # 9. Handle no-change
        if not field_records:
            promotion.mark_no_change()
            saved = self._promotion_repo.save(promotion)
            return _to_dto(saved)

        # 10. Apply promotion
        try:
            updates = {r.field_name: r.new_value for r in field_records}
            self._business_updater.update_fields(cmd.business_id, updates)
        except Exception as exc:
            promotion.fail(str(exc))
            saved = self._promotion_repo.save(promotion)
            raise

        promotion.apply(field_records)
        saved = self._promotion_repo.save(promotion)

        logger.info(
            "Verified RDB data promoted to business profile",
            extra={
                "promotion_id": str(saved.id),
                "business_id": str(cmd.business_id),
                "fields_count": len(field_records),
            },
        )
        return _to_dto(saved)

    def get_promotion_status(
        self, query: GetVerifiedPromotionStatusQuery
    ) -> PromotionDTO | None:
        """Get promotion status for a business + evidence."""
        promotion = self._promotion_repo.get_by_business_and_evidence(
            query.business_id, query.verification_evidence_id
        )
        if promotion is None:
            return None
        return _to_dto(promotion)

    def get_provenance(
        self, query: GetBusinessVerificationProvenanceQuery
    ) -> BusinessVerificationProvenanceDTO:
        """Get verification provenance for a business."""
        # Find the most recent APPLIED promotion for this business
        # This is a simplified query — in production you'd use a proper repository method
        return BusinessVerificationProvenanceDTO(
            registration_identity_verified=False,
        )


# ── Helpers ─────────────────────────────────────────────────────────


def _to_dto(promotion: Promotion) -> PromotionDTO:
    return PromotionDTO(
        id=str(promotion.id),
        business_id=str(promotion.business_id),
        document_id=str(promotion.document_id),
        status=promotion.status.value,
        fields_promoted=tuple(r.field_name for r in promotion.field_records),
        conflict_details=promotion.conflict_details,
        promoted_at=promotion.updated_at,
        policy_version=promotion.policy_version,
    )
