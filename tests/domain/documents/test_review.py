"""Domain tests for the Human Review Workflow — ReviewCase, decisions, corrections."""

import uuid
from datetime import datetime

import pytest

from domain.documents.errors import (
    InvalidReviewTransition,
    ReviewCaseAlreadyDecided,
    ReviewCaseNotAssigned,
    ReviewerNotAuthorized,
)
from domain.documents.review import (
    ReviewCase,
    ReviewCorrection,
    ReviewDecision,
    ReviewDecisionType,
    ReviewStatus,
    ResolvedRDBCandidate,
)


# ── Fixtures ───────────────────────────────────────────────────────


@pytest.fixture
def review_case():
    """A fresh OPEN review case."""
    return ReviewCase(
        id=uuid.uuid4(),
        document_id=uuid.uuid4(),
        validation_run_id=uuid.uuid4(),
        extraction_run_id=uuid.uuid4(),
        processing_run_id=uuid.uuid4(),
    )


@pytest.fixture
def assigned_reviewer_id():
    return uuid.uuid4()


@pytest.fixture
def another_reviewer_id():
    return uuid.uuid4()


# ── ReviewStatus tests ────────────────────────────────────────────


class TestReviewStatus:
    def test_status_values(self):
        assert ReviewStatus.OPEN.value == "open"
        assert ReviewStatus.ASSIGNED.value == "assigned"
        assert ReviewStatus.IN_REVIEW.value == "in_review"
        assert ReviewStatus.DECIDED.value == "decided"
        assert ReviewStatus.CLOSED.value == "closed"
        assert ReviewStatus.CANCELLED.value == "cancelled"

    def test_status_is_string_enum(self):
        assert isinstance(ReviewStatus.OPEN, str)


# ── ReviewCase creation ────────────────────────────────────────────


class TestReviewCaseCreation:
    def test_creates_open_by_default(self, review_case):
        assert review_case.status == ReviewStatus.OPEN
        assert review_case.assigned_reviewer_id is None
        assert review_case.decision is None

    def test_creates_with_correct_ids(self, review_case):
        assert review_case.document_id is not None
        assert review_case.validation_run_id is not None
        assert review_case.extraction_run_id is not None
        assert review_case.processing_run_id is not None

    def test_string_status_coercion(self):
        case = ReviewCase(
            id=uuid.uuid4(),
            document_id=uuid.uuid4(),
            validation_run_id=uuid.uuid4(),
            extraction_run_id=uuid.uuid4(),
            processing_run_id=uuid.uuid4(),
            status="open",
        )
        assert case.status == ReviewStatus.OPEN


# ── Assignment ─────────────────────────────────────────────────────


class TestAssignment:
    def test_assign_from_open(self, review_case, assigned_reviewer_id):
        review_case.assign(assigned_reviewer_id)
        assert review_case.status == ReviewStatus.ASSIGNED
        assert review_case.assigned_reviewer_id == assigned_reviewer_id
        assert review_case.assigned_at is not None

    def test_reassign(self, review_case, assigned_reviewer_id, another_reviewer_id):
        review_case.assign(assigned_reviewer_id)
        review_case.assign(another_reviewer_id)
        assert review_case.assigned_reviewer_id == another_reviewer_id

    def test_assign_requires_reviewer_id(self, review_case):
        with pytest.raises(ReviewerNotAuthorized):
            review_case.assign(uuid.UUID("00000000-0000-0000-0000-000000000000"))

    def test_cannot_assign_from_in_review(self, review_case, assigned_reviewer_id, another_reviewer_id):
        review_case.assign(assigned_reviewer_id)
        review_case.start_review(assigned_reviewer_id)
        # IN_REVIEW does not allow transition to ASSIGNED, so assign fails
        with pytest.raises(InvalidReviewTransition):
            review_case.assign(assigned_reviewer_id)

    def test_unassign(self, review_case, assigned_reviewer_id):
        review_case.assign(assigned_reviewer_id)
        review_case.unassign(assigned_reviewer_id)
        assert review_case.status == ReviewStatus.OPEN
        assert review_case.assigned_reviewer_id is None

    def test_unassign_wrong_reviewer(self, review_case, assigned_reviewer_id, another_reviewer_id):
        review_case.assign(assigned_reviewer_id)
        with pytest.raises(ReviewCaseNotAssigned):
            review_case.unassign(another_reviewer_id)


# ── Start review ───────────────────────────────────────────────────


class TestStartReview:
    def test_start_review(self, review_case, assigned_reviewer_id):
        review_case.assign(assigned_reviewer_id)
        review_case.start_review(assigned_reviewer_id)
        assert review_case.status == ReviewStatus.IN_REVIEW

    def test_cannot_start_without_assignment(self, review_case, assigned_reviewer_id):
        with pytest.raises(ReviewCaseNotAssigned):
            review_case.start_review(assigned_reviewer_id)

    def test_cannot_start_from_open(self, review_case, assigned_reviewer_id):
        with pytest.raises(ReviewCaseNotAssigned):
            review_case.start_review(assigned_reviewer_id)


# ── Decision recording ─────────────────────────────────────────────


class TestDecisionRecording:
    def test_approve(self, review_case, assigned_reviewer_id):
        review_case.assign(assigned_reviewer_id)
        review_case.start_review(assigned_reviewer_id)

        decision = ReviewDecision(
            id=uuid.uuid4(),
            review_case_id=review_case.id,
            reviewer_id=assigned_reviewer_id,
            decision_type=ReviewDecisionType.APPROVE,
            reason="All evidence looks correct.",
        )
        review_case.record_decision(decision)

        assert review_case.status == ReviewStatus.DECIDED
        assert review_case.decision.decision_type == ReviewDecisionType.APPROVE

    def test_reject(self, review_case, assigned_reviewer_id):
        review_case.assign(assigned_reviewer_id)
        review_case.start_review(assigned_reviewer_id)

        decision = ReviewDecision(
            id=uuid.uuid4(),
            review_case_id=review_case.id,
            reviewer_id=assigned_reviewer_id,
            decision_type=ReviewDecisionType.REJECT,
            reason="Document appears fraudulent.",
        )
        review_case.record_decision(decision)

        assert review_case.status == ReviewStatus.DECIDED
        assert review_case.decision.decision_type == ReviewDecisionType.REJECT

    def test_correct_and_approve(self, review_case, assigned_reviewer_id):
        review_case.assign(assigned_reviewer_id)
        review_case.start_review(assigned_reviewer_id)

        correction = ReviewCorrection(
            field_name="legal_name",
            original_candidate_value="ABC LTD",
            corrected_value="ABC LIMITED",
            reason="OCR truncated the last word.",
            reviewer_id=assigned_reviewer_id,
        )
        decision = ReviewDecision(
            id=uuid.uuid4(),
            review_case_id=review_case.id,
            reviewer_id=assigned_reviewer_id,
            decision_type=ReviewDecisionType.CORRECT_AND_APPROVE,
            reason="Minor OCR correction.",
            corrections=(correction,),
        )
        review_case.record_decision(decision)

        assert review_case.status == ReviewStatus.DECIDED
        assert review_case.decision.decision_type == ReviewDecisionType.CORRECT_AND_APPROVE
        assert len(review_case.decision.corrections) == 1

    def test_cannot_decide_twice(self, review_case, assigned_reviewer_id):
        review_case.assign(assigned_reviewer_id)
        review_case.start_review(assigned_reviewer_id)

        d1 = ReviewDecision(
            id=uuid.uuid4(),
            review_case_id=review_case.id,
            reviewer_id=assigned_reviewer_id,
            decision_type=ReviewDecisionType.APPROVE,
        )
        review_case.record_decision(d1)

        d2 = ReviewDecision(
            id=uuid.uuid4(),
            review_case_id=review_case.id,
            reviewer_id=assigned_reviewer_id,
            decision_type=ReviewDecisionType.REJECT,
        )
        with pytest.raises(ReviewCaseAlreadyDecided):
            review_case.record_decision(d2)

    def test_cannot_decide_from_open(self, review_case, assigned_reviewer_id):
        decision = ReviewDecision(
            id=uuid.uuid4(),
            review_case_id=review_case.id,
            reviewer_id=assigned_reviewer_id,
            decision_type=ReviewDecisionType.APPROVE,
        )
        with pytest.raises(InvalidReviewTransition):
            review_case.record_decision(decision)


# ── Close ──────────────────────────────────────────────────────────


class TestClose:
    def test_close_after_decision(self, review_case, assigned_reviewer_id):
        review_case.assign(assigned_reviewer_id)
        review_case.start_review(assigned_reviewer_id)

        decision = ReviewDecision(
            id=uuid.uuid4(),
            review_case_id=review_case.id,
            reviewer_id=assigned_reviewer_id,
            decision_type=ReviewDecisionType.APPROVE,
        )
        review_case.record_decision(decision)
        review_case.close()

        assert review_case.status == ReviewStatus.CLOSED

    def test_cannot_close_without_decision(self, review_case, assigned_reviewer_id):
        review_case.assign(assigned_reviewer_id)
        review_case.start_review(assigned_reviewer_id)
        with pytest.raises(InvalidReviewTransition):
            review_case.close()


# ── Cancel ─────────────────────────────────────────────────────────


class TestCancel:
    def test_cancel_open(self, review_case, assigned_reviewer_id):
        review_case.cancel(assigned_reviewer_id)
        assert review_case.status == ReviewStatus.CANCELLED

    def test_cancel_assigned(self, review_case, assigned_reviewer_id):
        review_case.assign(assigned_reviewer_id)
        review_case.cancel(assigned_reviewer_id)
        assert review_case.status == ReviewStatus.CANCELLED

    def test_cannot_cancel_in_review(self, review_case, assigned_reviewer_id):
        review_case.assign(assigned_reviewer_id)
        review_case.start_review(assigned_reviewer_id)
        with pytest.raises(InvalidReviewTransition):
            review_case.cancel(assigned_reviewer_id)

    def test_cannot_cancel_decided(self, review_case, assigned_reviewer_id):
        review_case.assign(assigned_reviewer_id)
        review_case.start_review(assigned_reviewer_id)
        decision = ReviewDecision(
            id=uuid.uuid4(),
            review_case_id=review_case.id,
            reviewer_id=assigned_reviewer_id,
            decision_type=ReviewDecisionType.APPROVE,
        )
        review_case.record_decision(decision)
        with pytest.raises(InvalidReviewTransition):
            review_case.cancel(assigned_reviewer_id)


# ── Resolved candidate ─────────────────────────────────────────────


class TestResolvedCandidate:
    def test_set_resolved_candidate(self, review_case):
        resolved = ResolvedRDBCandidate(
            source_candidate_id=uuid.uuid4(),
            review_case_id=review_case.id,
            review_decision_id=uuid.uuid4(),
            legal_name="ABC LIMITED",
            registration_identifier="12345",
        )
        review_case.set_resolved_candidate(resolved)
        assert review_case.resolved_candidate.legal_name == "ABC LIMITED"
        assert review_case.resolved_candidate.registration_identifier == "12345"


# ── Evidence immutability proof ────────────────────────────────────


class TestImmutabilityProof:
    def test_correction_preserves_original(self):
        correction = ReviewCorrection(
            field_name="legal_name",
            original_candidate_value="ABC LTD",
            corrected_value="ABC LIMITED",
            reason="OCR correction.",
        )
        assert correction.original_candidate_value == "ABC LTD"
        assert correction.corrected_value == "ABC LIMITED"

    def test_decision_is_frozen(self):
        decision = ReviewDecision(
            id=uuid.uuid4(),
            review_case_id=uuid.uuid4(),
            reviewer_id=uuid.uuid4(),
            decision_type=ReviewDecisionType.APPROVE,
        )
        with pytest.raises(AttributeError):
            decision.decision_type = ReviewDecisionType.REJECT

    def test_resolved_candidate_is_frozen(self):
        resolved = ResolvedRDBCandidate(
            source_candidate_id=uuid.uuid4(),
            review_case_id=uuid.uuid4(),
            review_decision_id=uuid.uuid4(),
        )
        with pytest.raises(AttributeError):
            resolved.legal_name = "CHANGED"
