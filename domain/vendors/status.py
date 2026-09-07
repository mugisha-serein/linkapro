"""Business Current Status Verification — domain models.

Increment 42 implements the authoritative business-status verification stage.

This answers a fundamentally different question from Increment 40:
  Increment 40: "Does the authoritative RDB source confirm this registration identity?"
  Increment 42: "What is the current authoritative status of this registered business?"

Core semantic separation:
  RDB registration identity VERIFIED ≠ business currently ACTIVE
  certificate verified ≠ current operating status verified
  RDB service unavailable ≠ business inactive
  no status source configured ≠ business inactive
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum

from domain.shared.utils import utc_now


# ── Authoritative business status (from external source) ────────────


class AuthoritativeBusinessStatus(str, Enum):
    """Current authoritative status of a registered business.

    These represent the actual business-registration status as reported
    by an authoritative external source.
    """

    ACTIVE = "active"
    INACTIVE = "inactive"
    DEREGISTERED = "deregistered"
    SUSPENDED = "suspended"
    UNKNOWN = "unknown"


# ── Technical verification outcome (did the source respond?) ────────


class StatusVerificationOutcome(str, Enum):
    """Technical outcome of the status verification attempt."""

    VERIFIED = "verified"  # source successfully returned a result
    NOT_VERIFIED = "not_verified"  # source completed but no record found
    UNAVAILABLE = "unavailable"  # source not reachable/configured
    FAILED = "failed"  # technical error


# ── Verification case lifecycle ─────────────────────────────────────


class StatusVerificationCaseStatus(str, Enum):
    """Lifecycle states for a status verification case."""

    PENDING = "pending"
    SUBMITTED = "submitted"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


_ALLOWED_STATUS_TRANSITIONS: dict[
    StatusVerificationCaseStatus, set[StatusVerificationCaseStatus]
] = {
    StatusVerificationCaseStatus.PENDING: {StatusVerificationCaseStatus.SUBMITTED},
    StatusVerificationCaseStatus.SUBMITTED: {
        StatusVerificationCaseStatus.PROCESSING,
        StatusVerificationCaseStatus.FAILED,
    },
    StatusVerificationCaseStatus.PROCESSING: {
        StatusVerificationCaseStatus.COMPLETED,
        StatusVerificationCaseStatus.FAILED,
    },
    StatusVerificationCaseStatus.COMPLETED: set(),
    StatusVerificationCaseStatus.FAILED: set(),
}


def is_valid_status_verification_transition(
    current: StatusVerificationCaseStatus,
    target: StatusVerificationCaseStatus,
) -> bool:
    return target in _ALLOWED_STATUS_TRANSITIONS.get(current, set())


# ── Retryable error codes ──────────────────────────────────────────

STATUS_RETRYABLE_ERROR_CODES = frozenset({
    "NETWORK_TIMEOUT",
    "SERVICE_UNAVAILABLE",
    "CONNECTION_RESET",
    "PROVIDER_5XX",
})

STATUS_PERMANENT_ERROR_CODES = frozenset({
    "UNKNOWN_REGISTRATION",
    "UNSUPPORTED_STATUS",
    "INVALID_REQUEST",
    "AUTHORIZATION_REJECTION",
    "MALFORMED_RESPONSE",
})


# ── Freshness policy ────────────────────────────────────────────────


@dataclass(frozen=True)
class StatusFreshnessPolicy:
    """Determines how long a status result is considered current."""

    ttl_hours: int = 24  # default: 24 hours
    stale_threshold_hours: int = 168  # 7 days — after this, status is stale

    def is_fresh(self, checked_at: datetime) -> bool:
        """Check if a status result is still fresh."""
        if checked_at is None:
            return False
        now = utc_now()
        age = now - checked_at
        return age < timedelta(hours=self.ttl_hours)

    def is_stale(self, checked_at: datetime) -> bool:
        """Check if a status result is stale (too old to be reliable)."""
        if checked_at is None:
            return True
        now = utc_now()
        age = now - checked_at
        return age >= timedelta(hours=self.stale_threshold_hours)


DEFAULT_FRESHNESS_POLICY = StatusFreshnessPolicy()


# ── StatusVerificationEvidence (immutable) ──────────────────────────


@dataclass(frozen=True)
class StatusVerificationEvidence:
    """Immutable evidence from a business status verification attempt.

    Once created, never mutated.
    """

    id: uuid.UUID
    verification_case_id: uuid.UUID
    business_id: uuid.UUID
    provider: str
    provider_reference: str = ""
    request_reference: str = ""
    checked_at: datetime | None = None
    outcome: StatusVerificationOutcome = StatusVerificationOutcome.UNAVAILABLE
    authoritative_status: AuthoritativeBusinessStatus | None = None
    registration_identifier: str | None = None
    legal_name: str | None = None
    matched_legal_name: str | None = None
    response_hash: str = ""
    adapter_name: str = ""
    adapter_version: str = ""
    status_policy_version: str = ""
    error_code: str | None = None
    error_message: str | None = None
    metadata: dict | None = None
    created_at: datetime = field(default_factory=utc_now)


# ── Status change record (immutable) ────────────────────────────────


@dataclass(frozen=True)
class StatusChangeRecord:
    """Immutable record of a business status change."""

    id: uuid.UUID
    business_id: uuid.UUID
    old_status: AuthoritativeBusinessStatus | None
    new_status: AuthoritativeBusinessStatus
    evidence_id: uuid.UUID
    verification_case_id: uuid.UUID
    checked_at: datetime | None = None
    policy_version: str = ""
    changed_by: str = "system"  # "system" or actor UUID
    changed_at: datetime = field(default_factory=utc_now)


# ── StatusVerificationCase aggregate ────────────────────────────────


@dataclass
class StatusVerificationCase:
    """Aggregate root for business current-status verification.

    Lifecycle: PENDING → SUBMITTED → PROCESSING → COMPLETED | FAILED

    The business outcome (ACTIVE/INACTIVE/DEREGISTERED) is in the evidence.
    The case status represents technical processing state.
    """

    id: uuid.UUID
    business_id: uuid.UUID
    registration_identifier: str
    status: StatusVerificationCaseStatus = StatusVerificationCaseStatus.PENDING
    evidence: StatusVerificationEvidence | None = None
    attempt_number: int = 1
    submitted_at: datetime | None = None
    completed_at: datetime | None = None
    metadata: dict | None = None
    created_at: datetime = field(default_factory=utc_now)
    updated_at: datetime = field(default_factory=utc_now)

    def __post_init__(self) -> None:
        if isinstance(self.status, str):
            object.__setattr__(
                self, "status", StatusVerificationCaseStatus(self.status)
            )

    def submit(self) -> None:
        if not is_valid_status_verification_transition(
            self.status, StatusVerificationCaseStatus.SUBMITTED
        ):
            from domain.documents.errors import InvalidVerificationTransition
            raise InvalidVerificationTransition(
                f"Cannot submit from status {self.status.value!r}."
            )
        object.__setattr__(self, "status", StatusVerificationCaseStatus.SUBMITTED)
        object.__setattr__(self, "submitted_at", utc_now())
        object.__setattr__(self, "updated_at", utc_now())

    def start_processing(self) -> None:
        if not is_valid_status_verification_transition(
            self.status, StatusVerificationCaseStatus.PROCESSING
        ):
            from domain.documents.errors import InvalidVerificationTransition
            raise InvalidVerificationTransition(
                f"Cannot start processing from status {self.status.value!r}."
            )
        object.__setattr__(self, "status", StatusVerificationCaseStatus.PROCESSING)
        object.__setattr__(self, "updated_at", utc_now())

    def complete(self, evidence: StatusVerificationEvidence) -> None:
        if not is_valid_status_verification_transition(
            self.status, StatusVerificationCaseStatus.COMPLETED
        ):
            from domain.documents.errors import InvalidVerificationTransition
            raise InvalidVerificationTransition(
                f"Cannot complete from status {self.status.value!r}."
            )
        object.__setattr__(self, "status", StatusVerificationCaseStatus.COMPLETED)
        object.__setattr__(self, "evidence", evidence)
        object.__setattr__(self, "completed_at", utc_now())
        object.__setattr__(self, "updated_at", utc_now())

    def fail(self, error_code: str, error_message: str | None = None) -> None:
        if not error_code:
            from domain.documents.errors import VerificationAlreadyCompleted
            raise VerificationAlreadyCompleted("error_code must not be empty")
        if not is_valid_status_verification_transition(
            self.status, StatusVerificationCaseStatus.FAILED
        ):
            from domain.documents.errors import InvalidVerificationTransition
            raise InvalidVerificationTransition(
                f"Cannot fail from status {self.status.value!r}."
            )
        object.__setattr__(self, "status", StatusVerificationCaseStatus.FAILED)
        object.__setattr__(self, "updated_at", utc_now())
        meta = dict(self.metadata or {})
        meta["error_code"] = error_code
        if error_message:
            meta["error_message"] = error_message
        object.__setattr__(self, "metadata", meta)

    @property
    def is_terminal(self) -> bool:
        return self.status in {
            StatusVerificationCaseStatus.COMPLETED,
            StatusVerificationCaseStatus.FAILED,
        }

    @property
    def business_outcome(self) -> AuthoritativeBusinessStatus | None:
        if self.evidence is None:
            return None
        return self.evidence.authoritative_status

    @property
    def verification_outcome(self) -> StatusVerificationOutcome | None:
        if self.evidence is None:
            return None
        return self.evidence.outcome
