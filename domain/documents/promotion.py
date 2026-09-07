"""Business Profile Promotion from Verified Data — domain models.

Increment 41 promotes authoritative, successfully verified RDB registration
identity into the application's business profile.

The fundamental rule:
    Official RDB Verification → VERIFIED Evidence → Promotion Policy → Business Profile Update

NOT:
    Human Review → Business Profile

This module owns:
    - promotion concept
    - promotion status
    - promotion policy
    - field-level promotion rules
    - identity conflict detection
    - provenance linking

The Business domain owns:
    - business profile invariants
    - which fields constitute official registration identity
    - allowable changes

The Document/Verification domain owns:
    - verification evidence
    - verification outcome
    - verification lineage
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum

from domain.shared.utils import utc_now

from .errors import (
    InvalidPromotionTransition,
    PromotionAlreadyApplied,
    PromotionConflict,
    PromotionNotEligible,
)


# ── Promotion status ────────────────────────────────────────────────


class PromotionStatus(str, Enum):
    """Lifecycle states for a promotion attempt."""

    PENDING = "pending"
    APPLIED = "applied"
    NO_CHANGE = "no_change"
    REJECTED = "rejected"
    FAILED = "failed"


_ALLOWED_PROMOTION_TRANSITIONS: dict[PromotionStatus, set[PromotionStatus]] = {
    PromotionStatus.PENDING: {
        PromotionStatus.APPLIED,
        PromotionStatus.NO_CHANGE,
        PromotionStatus.REJECTED,
        PromotionStatus.FAILED,
    },
    PromotionStatus.APPLIED: set(),  # terminal
    PromotionStatus.NO_CHANGE: set(),  # terminal
    PromotionStatus.REJECTED: set(),  # terminal
    PromotionStatus.FAILED: set(),  # terminal
}


def is_valid_promotion_transition(
    current: PromotionStatus, target: PromotionStatus
) -> bool:
    return target in _ALLOWED_PROMOTION_TRANSITIONS.get(current, set())


# ── Field promotion policy ─────────────────────────────────────────


class FieldPromotionPolicy(str, Enum):
    """Per-field promotion behavior."""

    PROMOTE = "promote"  # overwrite if different
    PROMOTE_IF_EMPTY = "promote_if_empty"  # only if current is empty
    DO_NOT_PROMOTE = "do_not_promote"  # never promote
    REQUIRES_REVIEW = "requires_review"  # needs manual resolution


# ── Data source ─────────────────────────────────────────────────────


class DataSource(str, Enum):
    """Origin of business profile data."""

    USER_PROVIDED = "user_provided"
    SYSTEM_DERIVED = "system_derived"
    HUMAN_REVIEWED = "human_reviewed"
    RDB_OFFICIAL = "rdb_official"


# ── Field promotion record (immutable) ──────────────────────────────


@dataclass(frozen=True)
class FieldPromotionRecord:
    """Immutable record of a single field promotion."""

    field_name: str
    old_value: str | None
    new_value: str | None
    source: DataSource
    verification_evidence_id: uuid.UUID | None = None
    promoted_at: datetime = field(default_factory=utc_now)


# ── Promotion record (immutable) ────────────────────────────────────


@dataclass(frozen=True)
class PromotionRecord:
    """Immutable record of a completed promotion.

    Preserves full provenance:
        business field → promotion → verification evidence → verification case → candidate → document
    """

    id: uuid.UUID
    business_id: uuid.UUID
    document_id: uuid.UUID
    verification_case_id: uuid.UUID
    verification_evidence_id: uuid.UUID
    resolved_candidate_id: uuid.UUID
    status: PromotionStatus
    field_records: tuple[FieldPromotionRecord, ...] = ()
    policy_version: str = ""
    promoted_by: uuid.UUID | None = None
    promoted_at: datetime = field(default_factory=utc_now)
    conflict_details: str | None = None


# ── VerifiedRegistrationIdentity (value object on business) ─────────


@dataclass(frozen=True)
class VerifiedRegistrationIdentity:
    """Verified registration identity that can be promoted to a business profile.

    This is the authoritative data from official RDB verification.
    """

    registration_identifier: str | None = None
    legal_name: str | None = None
    legal_form: str | None = None
    registered_address: str | None = None
    verification_evidence_id: uuid.UUID | None = None
    verified_at: datetime | None = None
    source: DataSource = DataSource.RDB_OFFICIAL


# ── Promotion policy ────────────────────────────────────────────────

# Default field-level promotion policy
DEFAULT_PROMOTION_POLICY: dict[str, FieldPromotionPolicy] = {
    "registration_identifier": FieldPromotionPolicy.PROMOTE,
    "legal_name": FieldPromotionPolicy.PROMOTE,
    "legal_form": FieldPromotionPolicy.PROMOTE,
    "registered_address": FieldPromotionPolicy.PROMOTE,
    "phone": FieldPromotionPolicy.PROMOTE_IF_EMPTY,
    "email": FieldPromotionPolicy.PROMOTE_IF_EMPTY,
    "po_box": FieldPromotionPolicy.PROMOTE_IF_EMPTY,
    "business_name": FieldPromotionPolicy.DO_NOT_PROMOTE,
    "category": FieldPromotionPolicy.DO_NOT_PROMOTE,
    "responsible_person": FieldPromotionPolicy.DO_NOT_PROMOTE,
    "parent_company": FieldPromotionPolicy.DO_NOT_PROMOTE,
    "business_activities": FieldPromotionPolicy.DO_NOT_PROMOTE,
}

PROMOTION_POLICY_VERSION = "1.0.0"


# ── Promotion aggregate ─────────────────────────────────────────────


@dataclass
class Promotion:
    """Promotion aggregate — orchestrates verified data promotion.

    Lifecycle: PENDING → APPLIED | NO_CHANGE | REJECTED | FAILED

    Enforces:
    - only VERIFIED evidence is eligible
    - identity conflict detection
    - field-level promotion policy
    - immutable promotion history
    - idempotency (one promotion per evidence)
    """

    id: uuid.UUID
    business_id: uuid.UUID
    document_id: uuid.UUID
    verification_case_id: uuid.UUID
    verification_evidence_id: uuid.UUID
    resolved_candidate_id: uuid.UUID
    status: PromotionStatus = PromotionStatus.PENDING
    field_records: tuple[FieldPromotionRecord, ...] = ()
    policy_version: str = PROMOTION_POLICY_VERSION
    promoted_by: uuid.UUID | None = None
    conflict_details: str | None = None
    created_at: datetime = field(default_factory=utc_now)
    updated_at: datetime = field(default_factory=utc_now)

    def __post_init__(self) -> None:
        if isinstance(self.status, str):
            object.__setattr__(self, "status", PromotionStatus(self.status))

    def apply(self, field_records: tuple[FieldPromotionRecord, ...]) -> None:
        """Transition PENDING → APPLIED with field promotion records."""
        if not is_valid_promotion_transition(self.status, PromotionStatus.APPLIED):
            raise InvalidPromotionTransition(
                f"Cannot apply from status {self.status.value!r}."
            )
        if not field_records:
            # No fields to promote — should be NO_CHANGE
            raise PromotionNotEligible("No fields eligible for promotion.")
        object.__setattr__(self, "status", PromotionStatus.APPLIED)
        object.__setattr__(self, "field_records", field_records)
        object.__setattr__(self, "updated_at", utc_now())

    def mark_no_change(self) -> None:
        """Transition PENDING → NO_CHANGE when profile already matches."""
        if not is_valid_promotion_transition(self.status, PromotionStatus.NO_CHANGE):
            raise InvalidPromotionTransition(
                f"Cannot mark no_change from status {self.status.value!r}."
            )
        object.__setattr__(self, "status", PromotionStatus.NO_CHANGE)
        object.__setattr__(self, "updated_at", utc_now())

    def reject(self, reason: str) -> None:
        """Transition PENDING → REJECTED (e.g. identity conflict)."""
        if not is_valid_promotion_transition(self.status, PromotionStatus.REJECTED):
            raise InvalidPromotionTransition(
                f"Cannot reject from status {self.status.value!r}."
            )
        object.__setattr__(self, "status", PromotionStatus.REJECTED)
        object.__setattr__(self, "conflict_details", reason)
        object.__setattr__(self, "updated_at", utc_now())

    def fail(self, reason: str) -> None:
        """Transition PENDING → FAILED (technical failure)."""
        if not is_valid_promotion_transition(self.status, PromotionStatus.FAILED):
            raise InvalidPromotionTransition(
                f"Cannot fail from status {self.status.value!r}."
            )
        object.__setattr__(self, "status", PromotionStatus.FAILED)
        object.__setattr__(self, "conflict_details", reason)
        object.__setattr__(self, "updated_at", utc_now())

    def to_record(self) -> PromotionRecord:
        """Convert to an immutable promotion record for history."""
        return PromotionRecord(
            id=self.id,
            business_id=self.business_id,
            document_id=self.document_id,
            verification_case_id=self.verification_case_id,
            verification_evidence_id=self.verification_evidence_id,
            resolved_candidate_id=self.resolved_candidate_id,
            status=self.status,
            field_records=self.field_records,
            policy_version=self.policy_version,
            promoted_by=self.promoted_by,
            promoted_at=self.updated_at,
            conflict_details=self.conflict_details,
        )

    @property
    def is_terminal(self) -> bool:
        return self.status in {
            PromotionStatus.APPLIED,
            PromotionStatus.NO_CHANGE,
            PromotionStatus.REJECTED,
            PromotionStatus.FAILED,
        }


# ── Promotion policy evaluation ─────────────────────────────────────


def evaluate_promotion(
    verified_data: dict,
    current_profile: dict,
    policy: dict[str, FieldPromotionPolicy] | None = None,
) -> tuple[tuple[FieldPromotionRecord, ...], list[str]]:
    """Evaluate which fields can be promoted based on policy.

    Returns:
        (field_records, conflict_messages)
    """
    if policy is None:
        policy = DEFAULT_PROMOTION_POLICY

    field_records: list[FieldPromotionRecord] = []
    conflicts: list[str] = []

    for field_name, field_policy in policy.items():
        if field_policy == FieldPromotionPolicy.DO_NOT_PROMOTE:
            continue

        verified_value = verified_data.get(field_name)
        current_value = current_profile.get(field_name)

        # Skip if no verified value
        if verified_value is None or (
            isinstance(verified_value, str) and not verified_value.strip()
        ):
            continue

        # Normalize for comparison
        v_normalized = str(verified_value).strip().lower() if verified_value else None
        c_normalized = str(current_value).strip().lower() if current_value else None

        if field_policy == FieldPromotionPolicy.PROMOTE:
            if v_normalized != c_normalized:
                # Identity conflict for registration_identifier
                if (
                    field_name == "registration_identifier"
                    and current_value is not None
                    and v_normalized != c_normalized
                ):
                    conflicts.append(
                        f"Registration identifier conflict: "
                        f"existing='{current_value}', verified='{verified_value}'"
                    )
                    continue
                field_records.append(FieldPromotionRecord(
                    field_name=field_name,
                    old_value=current_value,
                    new_value=str(verified_value),
                    source=DataSource.RDB_OFFICIAL,
                ))

        elif field_policy == FieldPromotionPolicy.PROMOTE_IF_EMPTY:
            if current_value is None or (
                isinstance(current_value, str) and not current_value.strip()
            ):
                field_records.append(FieldPromotionRecord(
                    field_name=field_name,
                    old_value=current_value,
                    new_value=str(verified_value),
                    source=DataSource.RDB_OFFICIAL,
                ))

        elif field_policy == FieldPromotionPolicy.REQUIRES_REVIEW:
            if v_normalized != c_normalized:
                conflicts.append(
                    f"Field '{field_name}' requires manual review: "
                    f"existing='{current_value}', verified='{verified_value}'"
                )

    return tuple(field_records), conflicts
