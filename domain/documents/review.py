"""Human Review Workflow domain models — ReviewCase, decisions, corrections.

Increment 39 introduces the human review layer that allows authorized
reviewers to inspect certificates requiring review, correct or confirm
extracted candidate data, and make explicit review decisions.

Review approval is NOT official RDB verification.
The reviewed/validated candidate is NOT yet officially verified business truth.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum

from domain.shared.utils import utc_now

from .errors import (
    InvalidReviewTransition,
    ReviewCaseAlreadyDecided,
    ReviewCaseNotAssigned,
    ReviewCaseNotFound,
    ReviewCorrectionValidationFailed,
    ReviewerNotAuthorized,
)


# ── Review status ───────────────────────────────────────────────────

class ReviewStatus(str, Enum):
    """Lifecycle states for a ReviewCase."""

    OPEN = "open"
    ASSIGNED = "assigned"
    IN_REVIEW = "in_review"
    DECIDED = "decided"
    CLOSED = "closed"
    CANCELLED = "cancelled"


_ALLOWED_REVIEW_TRANSITIONS: dict[ReviewStatus, set[ReviewStatus]] = {
    ReviewStatus.OPEN: {ReviewStatus.ASSIGNED, ReviewStatus.CANCELLED},
    ReviewStatus.ASSIGNED: {
        ReviewStatus.IN_REVIEW,
        ReviewStatus.OPEN,  # unassign
        ReviewStatus.ASSIGNED,  # re-assign to different reviewer
        ReviewStatus.CANCELLED,
    },
    ReviewStatus.IN_REVIEW: {
        ReviewStatus.DECIDED,
    },
    ReviewStatus.DECIDED: {ReviewStatus.CLOSED},
    ReviewStatus.CLOSED: set(),  # terminal
    ReviewStatus.CANCELLED: set(),  # terminal
}


def is_valid_review_transition(current: ReviewStatus, target: ReviewStatus) -> bool:
    """Return True if target is reachable from current."""
    return target in _ALLOWED_REVIEW_TRANSITIONS.get(current, set())


# ── Review decision type ────────────────────────────────────────────

class ReviewDecisionType(str, Enum):
    """Explicit review decision types."""

    APPROVE = "approve"
    CORRECT_AND_APPROVE = "correct_and_approve"
    REJECT = "reject"


# ── Review correction ───────────────────────────────────────────────

@dataclass(frozen=True)
class ReviewCorrection:
    """A single field correction made by a reviewer.

    Immutable.  Preserves full provenance of what was changed,
    what it was before, and why.
    """

    field_name: str
    original_candidate_value: str | None
    corrected_value: str | None
    reason: str = ""
    evidence_reference: str = ""
    reviewer_id: str = ""
    created_at: datetime = field(default_factory=utc_now)


# ── Review decision ─────────────────────────────────────────────────

@dataclass(frozen=True)
class ReviewDecision:
    """An immutable review decision record.

    Append-only: once created, a decision cannot be changed.
    A new review cycle creates a new ReviewCase.
    """

    id: uuid.UUID
    review_case_id: uuid.UUID
    reviewer_id: uuid.UUID
    decision_type: ReviewDecisionType
    reason: str = ""
    notes: str = ""
    corrections: tuple[ReviewCorrection, ...] = ()
    created_at: datetime = field(default_factory=utc_now)


# ── Resolved candidate ──────────────────────────────────────────────

@dataclass(frozen=True)
class ResolvedRDBCandidate:
    """Post-review resolved candidate data.

    Represents: automatic extraction + review corrections = resolved candidate.
    Must NOT replace the original extraction record.
    """

    source_candidate_id: uuid.UUID
    review_case_id: uuid.UUID
    review_decision_id: uuid.UUID
    certificate_family: str | None = None
    # Registration identity
    legal_name: str | None = None
    registration_identifier: str | None = None
    registration_date: str | None = None
    issue_date: str | None = None
    printing_date: str | None = None
    # Business identity
    business_name: str | None = None
    category: str | None = None
    legal_form: str | None = None
    # Address
    registered_address: str | None = None
    # Contact
    phone: str | None = None
    email: str | None = None
    po_box: str | None = None
    # Responsible person
    responsible_person: dict | None = None
    # Parent company (foreign)
    parent_company: dict | None = None
    # Activities
    business_activities: tuple[dict, ...] = ()
    # Provenance
    corrections_applied: tuple[ReviewCorrection, ...] = ()
    resolved_at: datetime = field(default_factory=utc_now)


# ── ReviewCase aggregate ────────────────────────────────────────────

@dataclass
class ReviewCase:
    """ReviewCase — aggregate root for the human review workflow.

    Lifecycle: OPEN → ASSIGNED → IN_REVIEW → DECIDED → CLOSED
    Cancellation: OPEN/ASSIGNED → CANCELLED

    Enforces:
    - explicit state transitions
    - reviewer identity on every action
    - assignment rules
    - decision immutability
    - correction provenance
    """

    id: uuid.UUID
    document_id: uuid.UUID
    validation_run_id: uuid.UUID
    extraction_run_id: uuid.UUID
    processing_run_id: uuid.UUID
    status: ReviewStatus = ReviewStatus.OPEN
    assigned_reviewer_id: uuid.UUID | None = None
    assigned_at: datetime | None = None
    decision: ReviewDecision | None = None
    resolved_candidate: ResolvedRDBCandidate | None = None
    metadata: dict | None = None
    created_at: datetime = field(default_factory=utc_now)
    updated_at: datetime = field(default_factory=utc_now)

    def __post_init__(self) -> None:
        if isinstance(self.status, str):
            object.__setattr__(self, "status", ReviewStatus(self.status))

    # ── Lifecycle methods ──────────────────────────────────────────

    def assign(self, reviewer_id: uuid.UUID) -> None:
        """Assign a reviewer to this case.

        Allowed from: OPEN, ASSIGNED (re-assign).
        """
        self._assert_authorized(reviewer_id)
        if not is_valid_review_transition(self.status, ReviewStatus.ASSIGNED):
            raise InvalidReviewTransition(
                f"Cannot assign reviewer from status {self.status.value!r}."
            )
        object.__setattr__(self, "status", ReviewStatus.ASSIGNED)
        object.__setattr__(self, "assigned_reviewer_id", reviewer_id)
        object.__setattr__(self, "assigned_at", utc_now())
        object.__setattr__(self, "updated_at", utc_now())

    def unassign(self, actor_id: uuid.UUID) -> None:
        """Unassign the current reviewer.

        Allowed from: ASSIGNED, IN_REVIEW → returns to OPEN or ASSIGNED.
        """
        self._assert_is_assigned(actor_id)
        if not is_valid_review_transition(self.status, ReviewStatus.OPEN):
            raise InvalidReviewTransition(
                f"Cannot unassign from status {self.status.value!r}."
            )
        object.__setattr__(self, "status", ReviewStatus.OPEN)
        object.__setattr__(self, "assigned_reviewer_id", None)
        object.__setattr__(self, "assigned_at", None)
        object.__setattr__(self, "updated_at", utc_now())

    def start_review(self, actor_id: uuid.UUID) -> None:
        """Begin active review.

        Allowed from: ASSIGNED.
        """
        self._assert_is_assigned(actor_id)
        if not is_valid_review_transition(self.status, ReviewStatus.IN_REVIEW):
            raise InvalidReviewTransition(
                f"Cannot start review from status {self.status.value!r}."
            )
        object.__setattr__(self, "status", ReviewStatus.IN_REVIEW)
        object.__setattr__(self, "updated_at", utc_now())

    def record_decision(self, decision: ReviewDecision) -> None:
        """Record an immutable review decision.

        Allowed from: IN_REVIEW.
        """
        if self.decision is not None:
            raise ReviewCaseAlreadyDecided(
                "This review case already has a decision."
            )
        if self.status != ReviewStatus.IN_REVIEW:
            raise InvalidReviewTransition(
                f"Cannot record decision from status {self.status.value!r}."
            )
        object.__setattr__(self, "decision", decision)
        object.__setattr__(self, "status", ReviewStatus.DECIDED)
        object.__setattr__(self, "updated_at", utc_now())

    def close(self) -> None:
        """Close the review case after decision.

        Allowed from: DECIDED.
        """
        if not is_valid_review_transition(self.status, ReviewStatus.CLOSED):
            raise InvalidReviewTransition(
                f"Cannot close from status {self.status.value!r}."
            )
        object.__setattr__(self, "status", ReviewStatus.CLOSED)
        object.__setattr__(self, "updated_at", utc_now())

    def cancel(self, actor_id: uuid.UUID) -> None:
        """Cancel the review case.

        Allowed from: OPEN, ASSIGNED.
        """
        if not is_valid_review_transition(self.status, ReviewStatus.CANCELLED):
            raise InvalidReviewTransition(
                f"Cannot cancel from status {self.status.value!r}."
            )
        object.__setattr__(self, "status", ReviewStatus.CANCELLED)
        object.__setattr__(self, "updated_at", utc_now())

    def set_resolved_candidate(self, resolved: ResolvedRDBCandidate) -> None:
        """Set the resolved candidate after CORRECT_AND_APPROVE."""
        object.__setattr__(self, "resolved_candidate", resolved)
        object.__setattr__(self, "updated_at", utc_now())

    # ── Guard helpers ──────────────────────────────────────────────

    def _assert_authorized(self, reviewer_id: uuid.UUID) -> None:
        """Ensure a reviewer_id is a valid non-zero UUID."""
        if reviewer_id is None or reviewer_id == uuid.UUID("00000000-0000-0000-0000-000000000000"):
            raise ReviewerNotAuthorized("reviewer_id must be a valid reviewer UUID.")

    def _assert_is_assigned(self, actor_id: uuid.UUID) -> None:
        """Ensure the actor is the assigned reviewer."""
        if self.assigned_reviewer_id is None:
            raise ReviewCaseNotAssigned("No reviewer is assigned to this case.")
        if self.assigned_reviewer_id != actor_id:
            raise ReviewCaseNotAssigned(
                "Actor is not the assigned reviewer."
            )
