"""RDB validation domain models — ValidationRun, findings, identity comparison.

Increment 38 introduces the validation and candidate-resolution layer
that assesses whether extracted candidate data is internally valid and
whether it sufficiently matches the intended LinkaPro business record.

Validation is NOT official RDB verification.
Validated candidate data is NOT verified business truth.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum

from domain.shared.utils import utc_now

from .errors import InvalidValidationRunTransition, ValidationRunValidationError


# ── Validation outcome ─────────────────────────────────────────────

class ValidationOutcome(str, Enum):
    """Overall result of the validation process."""

    VALIDATED = "validated"
    REQUIRES_REVIEW = "requires_review"
    REJECTED = "rejected"


# ── ValidationRun lifecycle ────────────────────────────────────────

class ValidationRunStatus(str, Enum):
    """Lifecycle states for a ValidationRun."""

    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


_ALLOWED_VALIDATION_TRANSITIONS: dict[
    ValidationRunStatus, set[ValidationRunStatus]
] = {
    ValidationRunStatus.PENDING: {ValidationRunStatus.RUNNING},
    ValidationRunStatus.RUNNING: {
        ValidationRunStatus.COMPLETED,
        ValidationRunStatus.FAILED,
    },
    ValidationRunStatus.COMPLETED: set(),
    ValidationRunStatus.FAILED: set(),
}


def is_valid_validation_transition(
    current: ValidationRunStatus, target: ValidationRunStatus
) -> bool:
    return target in _ALLOWED_VALIDATION_TRANSITIONS.get(current, set())


# ── Finding severity ───────────────────────────────────────────────

class FindingSeverity(str, Enum):
    """Severity of a validation finding."""

    ERROR = "error"
    WARNING = "warning"
    REVIEW = "review"
    INFO = "info"


# ── Field validation status ────────────────────────────────────────

class FieldStatus(str, Enum):
    """Status of a validated field."""

    VALID = "valid"
    INVALID = "invalid"
    MISSING = "missing"
    NOT_APPLICABLE = "not_applicable"
    AMBIGUOUS = "ambiguous"
    REQUIRES_REVIEW = "requires_review"


# ── Identity comparison ────────────────────────────────────────────

class IdentityMatchResult(str, Enum):
    """Result of identity comparison with LinkaPro business."""

    MATCH = "match"
    PARTIAL_MATCH = "partial_match"
    MISMATCH = "mismatch"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"


class IdentityStrength(str, Enum):
    """Strength of the identity match."""

    STRONG = "strong"
    MEDIUM = "medium"
    WEAK = "weak"


# ── ValidationFinding ──────────────────────────────────────────────

@dataclass(frozen=True)
class ValidationFinding:
    """A single validation finding.

    Structured, machine-readable finding with provenance.
    """

    field: str
    code: str
    severity: FindingSeverity
    message: str
    actual_value: str | None = None
    expected_rule: str = ""
    evidence_reference: str = ""  # UUID of FieldEvidence or extraction_run_id
    requires_review: bool = False
    metadata: dict | None = None


# ── FieldValidationResult ──────────────────────────────────────────

@dataclass(frozen=True)
class FieldValidationResult:
    """Validation result for a single field."""

    field: str
    status: FieldStatus
    candidate_value: str | None = None
    normalized_comparison_value: str | None = None
    confidence: float | None = None
    findings: tuple[ValidationFinding, ...] = ()
    evidence_reference: str = ""


# ── IdentityComparisonResult ───────────────────────────────────────

@dataclass(frozen=True)
class IdentityComparisonResult:
    """Result of comparing candidate data against LinkaPro business record."""

    result: IdentityMatchResult
    strength: IdentityStrength = IdentityStrength.WEAK
    matched_fields: tuple[str, ...] = ()
    mismatched_fields: tuple[str, ...] = ()
    supporting_fields: tuple[str, ...] = ()
    reasons: tuple[str, ...] = ()


# ── ValidationRun ──────────────────────────────────────────────────

@dataclass
class ValidationRun:
    """ValidationRun — represents one validation attempt.

    A document may have multiple ValidationRuns (e.g. different
    validator versions).  Each run is an independent record.

    Lifecycle: PENDING → RUNNING → COMPLETED | FAILED
    """

    id: uuid.UUID
    document_id: uuid.UUID
    extraction_run_id: uuid.UUID
    status: ValidationRunStatus = ValidationRunStatus.PENDING
    validator_name: str | None = None
    validator_version: str | None = None
    overall_result: ValidationOutcome | None = None
    error_code: str | None = None
    error_message: str | None = None
    metadata: dict | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime = field(default_factory=utc_now)
    updated_at: datetime = field(default_factory=utc_now)

    def __post_init__(self) -> None:
        if isinstance(self.status, str):
            object.__setattr__(
                self, "status", ValidationRunStatus(self.status)
            )
        if isinstance(self.overall_result, str) and self.overall_result:
            object.__setattr__(
                self, "overall_result", ValidationOutcome(self.overall_result)
            )

    def start(self) -> None:
        """Transition PENDING → RUNNING."""
        if not is_valid_validation_transition(
            self.status, ValidationRunStatus.RUNNING
        ):
            raise InvalidValidationRunTransition(
                f"Cannot transition ValidationRun from {self.status.value!r} to running."
            )
        object.__setattr__(self, "status", ValidationRunStatus.RUNNING)
        object.__setattr__(self, "started_at", utc_now())
        object.__setattr__(self, "updated_at", utc_now())

    def complete(self, outcome: ValidationOutcome) -> None:
        """Transition RUNNING → COMPLETED with outcome."""
        if not is_valid_validation_transition(
            self.status, ValidationRunStatus.COMPLETED
        ):
            raise InvalidValidationRunTransition(
                f"Cannot transition ValidationRun from {self.status.value!r} to completed."
            )
        object.__setattr__(self, "status", ValidationRunStatus.COMPLETED)
        object.__setattr__(self, "overall_result", outcome)
        object.__setattr__(self, "completed_at", utc_now())
        object.__setattr__(self, "updated_at", utc_now())

    def fail(self, error_code: str, error_message: str | None = None) -> None:
        """Transition RUNNING → FAILED."""
        if not error_code:
            raise ValidationRunValidationError("error_code must not be empty")
        if not is_valid_validation_transition(
            self.status, ValidationRunStatus.FAILED
        ):
            raise InvalidValidationRunTransition(
                f"Cannot transition ValidationRun from {self.status.value!r} to failed."
            )
        object.__setattr__(self, "status", ValidationRunStatus.FAILED)
        object.__setattr__(self, "error_code", error_code)
        object.__setattr__(self, "error_message", error_message)
        object.__setattr__(self, "updated_at", utc_now())
