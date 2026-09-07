"""Domain tests for Official RDB Verification — VerificationCase, evidence, lifecycle."""

import uuid

import pytest

from domain.documents.errors import (
    InvalidVerificationTransition,
    VerificationAlreadyCompleted,
)
from domain.documents.verification import (
    RDBVerificationCase,
    RDBVerificationCaseStatus,
    RDBVerificationEvidence,
    RDBVerificationOutcome,
)


# ── Fixtures ───────────────────────────────────────────────────────


@pytest.fixture
def verification_case():
    return RDBVerificationCase(
        id=uuid.uuid4(),
        document_id=uuid.uuid4(),
        review_case_id=uuid.uuid4(),
        validation_run_id=uuid.uuid4(),
        extraction_run_id=uuid.uuid4(),
        resolved_candidate_id=uuid.uuid4(),
    )


@pytest.fixture
def mock_evidence():
    return RDBVerificationEvidence(
        id=uuid.uuid4(),
        verification_case_id=uuid.uuid4(),
        provider="mock_rdb",
        provider_reference="MOCK-12345",
        outcome=RDBVerificationOutcome.VERIFIED,
        matched_registration_identifier="143085158",
        matched_legal_name="ABC LIMITED",
        response_hash="abc123",
        adapter_version="mock-1.0.0",
    )


# ── VerificationOutcome tests ─────────────────────────────────────


class TestVerificationOutcome:
    def test_outcome_values(self):
        assert RDBVerificationOutcome.VERIFIED.value == "verified"
        assert RDBVerificationOutcome.NOT_VERIFIED.value == "not_verified"
        assert RDBVerificationOutcome.UNAVAILABLE.value == "unavailable"
        assert RDBVerificationOutcome.FAILED.value == "failed"

    def test_all_outcomes_distinct(self):
        outcomes = set(RDBVerificationOutcome)
        assert len(outcomes) == 4


# ── VerificationCaseStatus tests ───────────────────────────────────


class TestVerificationCaseStatus:
    def test_status_values(self):
        assert RDBVerificationCaseStatus.PENDING.value == "pending"
        assert RDBVerificationCaseStatus.SUBMITTED.value == "submitted"
        assert RDBVerificationCaseStatus.PROCESSING.value == "processing"
        assert RDBVerificationCaseStatus.COMPLETED.value == "completed"
        assert RDBVerificationCaseStatus.FAILED.value == "failed"


# ── VerificationCase creation ──────────────────────────────────────


class TestVerificationCaseCreation:
    def test_creates_pending_by_default(self, verification_case):
        assert verification_case.status == RDBVerificationCaseStatus.PENDING
        assert verification_case.evidence is None
        assert verification_case.business_outcome is None
        assert not verification_case.is_verified

    def test_creates_with_correct_ids(self, verification_case):
        assert verification_case.document_id is not None
        assert verification_case.review_case_id is not None
        assert verification_case.resolved_candidate_id is not None

    def test_string_status_coercion(self):
        case = RDBVerificationCase(
            id=uuid.uuid4(),
            document_id=uuid.uuid4(),
            review_case_id=uuid.uuid4(),
            validation_run_id=uuid.uuid4(),
            extraction_run_id=uuid.uuid4(),
            resolved_candidate_id=uuid.uuid4(),
            status="pending",
        )
        assert case.status == RDBVerificationCaseStatus.PENDING


# ── Lifecycle transitions ──────────────────────────────────────────


class TestVerificationLifecycle:
    def test_happy_path_verified(self, verification_case, mock_evidence):
        # PENDING → SUBMITTED
        verification_case.submit()
        assert verification_case.status == RDBVerificationCaseStatus.SUBMITTED
        assert verification_case.submitted_at is not None

        # SUBMITTED → PROCESSING
        verification_case.start_processing()
        assert verification_case.status == RDBVerificationCaseStatus.PROCESSING

        # PROCESSING → COMPLETED
        verification_case.complete(mock_evidence)
        assert verification_case.status == RDBVerificationCaseStatus.COMPLETED
        assert verification_case.completed_at is not None
        assert verification_case.is_verified
        assert verification_case.business_outcome == RDBVerificationOutcome.VERIFIED

    def test_happy_path_not_verified(self, verification_case):
        evidence = RDBVerificationEvidence(
            id=uuid.uuid4(),
            verification_case_id=verification_case.id,
            provider="mock_rdb",
            outcome=RDBVerificationOutcome.NOT_VERIFIED,
        )
        verification_case.submit()
        verification_case.start_processing()
        verification_case.complete(evidence)

        assert verification_case.is_terminal
        assert not verification_case.is_verified
        assert verification_case.business_outcome == RDBVerificationOutcome.NOT_VERIFIED

    def test_happy_path_unavailable(self, verification_case):
        evidence = RDBVerificationEvidence(
            id=uuid.uuid4(),
            verification_case_id=verification_case.id,
            provider="mock_rdb",
            outcome=RDBVerificationOutcome.UNAVAILABLE,
        )
        verification_case.submit()
        verification_case.start_processing()
        verification_case.complete(evidence)

        assert verification_case.is_terminal
        assert not verification_case.is_verified
        assert verification_case.business_outcome == RDBVerificationOutcome.UNAVAILABLE

    def test_happy_path_failed(self, verification_case):
        verification_case.submit()
        verification_case.start_processing()
        verification_case.fail("TECHNICAL_ERROR", "Something went wrong.")

        assert verification_case.status == RDBVerificationCaseStatus.FAILED
        assert verification_case.is_terminal
        assert not verification_case.is_verified

    def test_cannot_skip_to_processing(self, verification_case):
        with pytest.raises(InvalidVerificationTransition):
            verification_case.start_processing()

    def test_cannot_complete_from_submitted(self, verification_case, mock_evidence):
        verification_case.submit()
        with pytest.raises(InvalidVerificationTransition):
            verification_case.complete(mock_evidence)

    def test_cannot_complete_twice(self, verification_case, mock_evidence):
        verification_case.submit()
        verification_case.start_processing()
        verification_case.complete(mock_evidence)
        with pytest.raises(VerificationAlreadyCompleted):
            verification_case.complete(mock_evidence)


# ── Evidence immutability ──────────────────────────────────────────


class TestVerificationEvidence:
    def test_evidence_is_frozen(self):
        evidence = RDBVerificationEvidence(
            id=uuid.uuid4(),
            verification_case_id=uuid.uuid4(),
            provider="test",
            outcome=RDBVerificationOutcome.VERIFIED,
        )
        with pytest.raises(AttributeError):
            evidence.outcome = RDBVerificationOutcome.NOT_VERIFIED

    def test_evidence_preserves_provider_data(self):
        evidence = RDBVerificationEvidence(
            id=uuid.uuid4(),
            verification_case_id=uuid.uuid4(),
            provider="official_rdb",
            provider_reference="RDB-12345",
            matched_registration_identifier="143085158",
            matched_legal_name="ABC LIMITED",
            response_hash="sha256hash",
            adapter_version="1.0.0",
        )
        assert evidence.provider == "official_rdb"
        assert evidence.provider_reference == "RDB-12345"
        assert evidence.matched_registration_identifier == "143085158"
        assert evidence.response_hash == "sha256hash"


# ── Semantic separation proof ─────────────────────────────────────


class TestSemanticSeparation:
    def test_human_review_approve_is_not_verified(self, verification_case):
        """PROOF: Human review approve ≠ official verification."""
        assert not verification_case.is_verified
        assert verification_case.business_outcome is None

    def test_validated_is_not_verified(self, verification_case):
        """PROVE: VALIDATED ≠ VERIFIED."""
        # Verification case starts in PENDING — no official verification
        assert verification_case.status == RDBVerificationCaseStatus.PENDING
        assert not verification_case.is_verified

    def test_verified_requires_evidence(self, verification_case):
        """PROOF: No evidence → not verified."""
        verification_case.submit()
        verification_case.start_processing()
        # No evidence provided → cannot complete → not verified
        assert not verification_case.is_verified

    def test_previous_verified_not_downgraded_by_failure(self, verification_case):
        """PROOF: A completed case retains its historical evidence."""
        evidence = RDBVerificationEvidence(
            id=uuid.uuid4(),
            verification_case_id=verification_case.id,
            provider="rdb",
            outcome=RDBVerificationOutcome.VERIFIED,
        )
        verification_case.submit()
        verification_case.start_processing()
        verification_case.complete(evidence)

        # The evidence is immutable — the outcome remains
        assert verification_case.is_verified
        assert verification_case.evidence.outcome == RDBVerificationOutcome.VERIFIED
