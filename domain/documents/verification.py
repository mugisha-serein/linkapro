"""Official RDB Verification domain models — VerificationCase, outcomes, evidence.

Increment 40 introduces the official RDB verification layer that establishes
a strict boundary between human review and authoritative external verification.

The core rule is:
    OCR ≠ Extraction ≠ Validation ≠ Human Review ≠ Official RDB Verification

Only an authorized, real, authoritative RDB verification mechanism may
produce a VERIFIED outcome.  No other mechanism may claim official verification.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum

from domain.shared.utils import utc_now

from .errors import (
    InvalidVerificationTransition,
    VerificationAlreadyCompleted,
    VerificationNotConfigured,
)


# ── Verification outcome (business result from external mechanism) ──


class RDBVerificationOutcome(str, Enum):
    """Authoritative verification result from the official RDB mechanism."""

    VERIFIED = "verified"
    NOT_VERIFIED = "not_verified"
    UNAVAILABLE = "unavailable"
    FAILED = "failed"


# ── Verification case lifecycle (technical processing state) ────────


class RDBVerificationCaseStatus(str, Enum):
    """Lifecycle states for a verification case — technical processing state."""

    PENDING = "pending"
    SUBMITTED = "submitted"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


_ALLOWED_VERIFICATION_TRANSITIONS: dict[
    RDBVerificationCaseStatus, set[RDBVerificationCaseStatus]
] = {
    RDBVerificationCaseStatus.PENDING: {RDBVerificationCaseStatus.SUBMITTED},
    RDBVerificationCaseStatus.SUBMITTED: {
        RDBVerificationCaseStatus.PROCESSING,
        RDBVerificationCaseStatus.FAILED,
    },
    RDBVerificationCaseStatus.PROCESSING: {
        RDBVerificationCaseStatus.COMPLETED,
        RDBVerificationCaseStatus.FAILED,
    },
    RDBVerificationCaseStatus.COMPLETED: set(),  # terminal
    RDBVerificationCaseStatus.FAILED: set(),  # terminal
}


def is_valid_verification_transition(
    current: RDBVerificationCaseStatus, target: RDBVerificationCaseStatus
) -> bool:
    return target in _ALLOWED_VERIFICATION_TRANSITIONS.get(current, set())


# ── Retryable error codes ──────────────────────────────────────────

VERIFICATION_RETRYABLE_ERROR_CODES = frozenset({
    "NETWORK_TIMEOUT",
    "SERVICE_UNAVAILABLE",
    "CONNECTION_RESET",
    "PROVIDER_5XX",
    "AUTH_INFRASTRUCTURE_FAILURE",
})

VERIFICATION_PERMANENT_ERROR_CODES = frozenset({
    "UNSUPPORTED_CERTIFICATE_FAMILY",
    "INVALID_CANDIDATE",
    "PROVIDER_CONTRACT_VIOLATION",
    "PERMANENT_AUTH_REJECTION",
    "NOT_VERIFIED",
})


# ── VerificationEvidence (immutable) ───────────────────────────────


@dataclass(frozen=True)
class RDBVerificationEvidence:
    """Immutable evidence from an official RDB verification attempt.

    Once created, this record must never be mutated.
    A future verification attempt creates new evidence.
    """

    id: uuid.UUID
    verification_case_id: uuid.UUID
    provider: str
    provider_reference: str = ""
    request_reference: str = ""
    verification_timestamp: datetime | None = None
    outcome: RDBVerificationOutcome = RDBVerificationOutcome.UNAVAILABLE
    matched_registration_identifier: str | None = None
    matched_legal_name: str | None = None
    response_hash: str = ""  # SHA-256 of the provider response
    response_snapshot_reference: str = ""
    adapter_name: str = ""
    adapter_version: str = ""
    verification_policy_version: str = ""
    error_code: str | None = None
    error_message: str | None = None
    metadata: dict | None = None
    created_at: datetime = field(default_factory=utc_now)


# ── VerificationCase aggregate ──────────────────────────────────────


@dataclass
class RDBVerificationCase:
    """VerificationCase — aggregate root for official RDB verification.

    This is a SEPARATE domain concept from ReviewCase.
    Human review and official verification are different business processes.

    Lifecycle: PENDING → SUBMITTED → PROCESSING → COMPLETED | FAILED

    The business outcome (VERIFIED / NOT_VERIFIED) is stored in
    the verification evidence, NOT in the case status.
    The case status represents technical processing state.
    """

    id: uuid.UUID
    document_id: uuid.UUID
    review_case_id: uuid.UUID
    validation_run_id: uuid.UUID
    extraction_run_id: uuid.UUID
    resolved_candidate_id: uuid.UUID
    status: RDBVerificationCaseStatus = RDBVerificationCaseStatus.PENDING
    submitted_at: datetime | None = None
    completed_at: datetime | None = None
    evidence: RDBVerificationEvidence | None = None
    metadata: dict | None = None
    created_at: datetime = field(default_factory=utc_now)
    updated_at: datetime = field(default_factory=utc_now)

    def __post_init__(self) -> None:
        if isinstance(self.status, str):
            object.__setattr__(
                self, "status", RDBVerificationCaseStatus(self.status)
            )

    # ── Lifecycle methods ──────────────────────────────────────────

    def submit(self) -> None:
        """Transition PENDING → SUBMITTED."""
        if not is_valid_verification_transition(
            self.status, RDBVerificationCaseStatus.SUBMITTED
        ):
            raise InvalidVerificationTransition(
                f"Cannot submit from status {self.status.value!r}."
            )
        object.__setattr__(self, "status", RDBVerificationCaseStatus.SUBMITTED)
        object.__setattr__(self, "submitted_at", utc_now())
        object.__setattr__(self, "updated_at", utc_now())

    def start_processing(self) -> None:
        """Transition SUBMITTED → PROCESSING."""
        if not is_valid_verification_transition(
            self.status, RDBVerificationCaseStatus.PROCESSING
        ):
            raise InvalidVerificationTransition(
                f"Cannot start processing from status {self.status.value!r}."
            )
        object.__setattr__(self, "status", RDBVerificationCaseStatus.PROCESSING)
        object.__setattr__(self, "updated_at", utc_now())

    def complete(self, evidence: RDBVerificationEvidence) -> None:
        """Transition PROCESSING → COMPLETED with evidence."""
        if self.evidence is not None:
            raise VerificationAlreadyCompleted(
                "This verification case already has evidence."
            )
        if not is_valid_verification_transition(
            self.status, RDBVerificationCaseStatus.COMPLETED
        ):
            raise InvalidVerificationTransition(
                f"Cannot complete from status {self.status.value!r}."
            )
        object.__setattr__(self, "status", RDBVerificationCaseStatus.COMPLETED)
        object.__setattr__(self, "evidence", evidence)
        object.__setattr__(self, "completed_at", utc_now())
        object.__setattr__(self, "updated_at", utc_now())

    def fail(self, error_code: str, error_message: str | None = None) -> None:
        """Transition to FAILED (from SUBMITTED or PROCESSING)."""
        if not error_code:
            raise VerificationAlreadyCompleted("error_code must not be empty")
        target = RDBVerificationCaseStatus.FAILED
        if not is_valid_verification_transition(self.status, target):
            raise InvalidVerificationTransition(
                f"Cannot fail from status {self.status.value!r}."
            )
        object.__setattr__(self, "status", target)
        object.__setattr__(self, "updated_at", utc_now())
        # Store error in metadata
        meta = dict(self.metadata or {})
        meta["error_code"] = error_code
        if error_message:
            meta["error_message"] = error_message
        object.__setattr__(self, "metadata", meta)

    @property
    def is_terminal(self) -> bool:
        """Check if the case is in a terminal state."""
        return self.status in {
            RDBVerificationCaseStatus.COMPLETED,
            RDBVerificationCaseStatus.FAILED,
        }

    @property
    def business_outcome(self) -> RDBVerificationOutcome | None:
        """Return the business outcome from evidence, or None."""
        if self.evidence is None:
            return None
        return self.evidence.outcome

    @property
    def is_verified(self) -> bool:
        """Check if this verification case produced a VERIFIED outcome."""
        return (
            self.evidence is not None
            and self.evidence.outcome == RDBVerificationOutcome.VERIFIED
        )
