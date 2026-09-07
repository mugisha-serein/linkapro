"""Domain tests for Business Current Status Verification."""

import uuid
from datetime import datetime, timedelta

import pytest

from domain.shared.utils import utc_now
from domain.vendors.status import (
    AuthoritativeBusinessStatus,
    StatusVerificationCase,
    StatusVerificationCaseStatus,
    StatusVerificationEvidence,
    StatusVerificationOutcome,
    StatusFreshnessPolicy,
    DEFAULT_FRESHNESS_POLICY,
)


# ── Fixtures ───────────────────────────────────────────────────────


@pytest.fixture
def status_case():
    return StatusVerificationCase(
        id=uuid.uuid4(),
        business_id=uuid.uuid4(),
        registration_identifier="143085158",
    )


# ── Status enums ───────────────────────────────────────────────────


class TestAuthoritativeBusinessStatus:
    def test_values(self):
        assert AuthoritativeBusinessStatus.ACTIVE.value == "active"
        assert AuthoritativeBusinessStatus.INACTIVE.value == "inactive"
        assert AuthoritativeBusinessStatus.DEREGISTERED.value == "deregistered"
        assert AuthoritativeBusinessStatus.SUSPENDED.value == "suspended"
        assert AuthoritativeBusinessStatus.UNKNOWN.value == "unknown"

    def test_all_distinct(self):
        assert len(set(AuthoritativeBusinessStatus)) == 5


class TestStatusVerificationOutcome:
    def test_values(self):
        assert StatusVerificationOutcome.VERIFIED.value == "verified"
        assert StatusVerificationOutcome.NOT_VERIFIED.value == "not_verified"
        assert StatusVerificationOutcome.UNAVAILABLE.value == "unavailable"
        assert StatusVerificationOutcome.FAILED.value == "failed"


# ── Freshness policy ───────────────────────────────────────────────


class TestFreshnessPolicy:
    def test_fresh_within_ttl(self):
        policy = StatusFreshnessPolicy(ttl_hours=24)
        checked_at = utc_now() - timedelta(hours=1)
        assert policy.is_fresh(checked_at)

    def test_stale_after_ttl(self):
        policy = StatusFreshnessPolicy(ttl_hours=24)
        checked_at = utc_now() - timedelta(hours=25)
        assert not policy.is_fresh(checked_at)

    def test_stale_threshold(self):
        policy = StatusFreshnessPolicy(ttl_hours=24, stale_threshold_hours=168)
        checked_at = utc_now() - timedelta(hours=200)
        assert policy.is_stale(checked_at)

    def test_not_stale_within_threshold(self):
        policy = StatusFreshnessPolicy(ttl_hours=24, stale_threshold_hours=168)
        checked_at = utc_now() - timedelta(hours=50)
        assert not policy.is_stale(checked_at)

    def test_none_checked_at_not_fresh(self):
        policy = StatusFreshnessPolicy()
        assert not policy.is_fresh(None)

    def test_none_checked_at_is_stale(self):
        policy = StatusFreshnessPolicy()
        assert policy.is_stale(None)


# ── StatusVerificationCase lifecycle ───────────────────────────────


class TestCaseLifecycle:
    def test_happy_path_active(self, status_case):
        evidence = StatusVerificationEvidence(
            id=uuid.uuid4(),
            verification_case_id=status_case.id,
            business_id=status_case.business_id,
            provider="mock",
            outcome=StatusVerificationOutcome.VERIFIED,
            authoritative_status=AuthoritativeBusinessStatus.ACTIVE,
        )
        status_case.submit()
        assert status_case.status == StatusVerificationCaseStatus.SUBMITTED

        status_case.start_processing()
        assert status_case.status == StatusVerificationCaseStatus.PROCESSING

        status_case.complete(evidence)
        assert status_case.status == StatusVerificationCaseStatus.COMPLETED
        assert status_case.business_outcome == AuthoritativeBusinessStatus.ACTIVE
        assert status_case.verification_outcome == StatusVerificationOutcome.VERIFIED

    def test_happy_path_deregistered(self, status_case):
        evidence = StatusVerificationEvidence(
            id=uuid.uuid4(),
            verification_case_id=status_case.id,
            business_id=status_case.business_id,
            provider="mock",
            outcome=StatusVerificationOutcome.VERIFIED,
            authoritative_status=AuthoritativeBusinessStatus.DEREGISTERED,
        )
        status_case.submit()
        status_case.start_processing()
        status_case.complete(evidence)

        assert status_case.business_outcome == AuthoritativeBusinessStatus.DEREGISTERED
        assert status_case.is_terminal

    def test_happy_path_unavailable(self, status_case):
        evidence = StatusVerificationEvidence(
            id=uuid.uuid4(),
            verification_case_id=status_case.id,
            business_id=status_case.business_id,
            provider="mock",
            outcome=StatusVerificationOutcome.UNAVAILABLE,
        )
        status_case.submit()
        status_case.start_processing()
        status_case.complete(evidence)

        assert status_case.verification_outcome == StatusVerificationOutcome.UNAVAILABLE
        assert status_case.business_outcome is None  # no status from unavailable

    def test_happy_path_failed(self, status_case):
        status_case.submit()
        status_case.start_processing()
        status_case.fail("TECHNICAL_ERROR", "Something went wrong.")

        assert status_case.status == StatusVerificationCaseStatus.FAILED
        assert status_case.is_terminal
        assert status_case.business_outcome is None

    def test_cannot_skip_to_processing(self, status_case):
        with pytest.raises(Exception):
            status_case.start_processing()

    def test_cannot_complete_from_submitted(self, status_case):
        evidence = StatusVerificationEvidence(
            id=uuid.uuid4(),
            verification_case_id=status_case.id,
            business_id=status_case.business_id,
            provider="mock",
            outcome=StatusVerificationOutcome.VERIFIED,
            authoritative_status=AuthoritativeBusinessStatus.ACTIVE,
        )
        status_case.submit()
        with pytest.raises(Exception):
            status_case.complete(evidence)

    def test_cannot_complete_twice(self, status_case):
        evidence = StatusVerificationEvidence(
            id=uuid.uuid4(),
            verification_case_id=status_case.id,
            business_id=status_case.business_id,
            provider="mock",
            outcome=StatusVerificationOutcome.VERIFIED,
            authoritative_status=AuthoritativeBusinessStatus.ACTIVE,
        )
        status_case.submit()
        status_case.start_processing()
        status_case.complete(evidence)
        with pytest.raises(Exception):
            status_case.complete(evidence)


# ── Semantic separation proof ─────────────────────────────────────


class TestSemanticSeparation:
    def test_unavailable_not_inactive(self, status_case):
        """PROOF: UNAVAILABLE ≠ INACTIVE."""
        evidence = StatusVerificationEvidence(
            id=uuid.uuid4(),
            verification_case_id=status_case.id,
            business_id=status_case.business_id,
            provider="mock",
            outcome=StatusVerificationOutcome.UNAVAILABLE,
        )
        status_case.submit()
        status_case.start_processing()
        status_case.complete(evidence)

        assert status_case.business_outcome is None
        assert status_case.verification_outcome == StatusVerificationOutcome.UNAVAILABLE

    def test_failed_not_inactive(self, status_case):
        """PROOF: FAILED ≠ INACTIVE."""
        status_case.submit()
        status_case.start_processing()
        status_case.fail("TECHNICAL_ERROR")

        assert status_case.business_outcome is None

    def test_unknown_not_inactive(self):
        """PROOF: UNKNOWN ≠ INACTIVE."""
        assert AuthoritativeBusinessStatus.UNKNOWN != AuthoritativeBusinessStatus.INACTIVE

    def test_registration_verified_not_active(self):
        """PROOF: Registration VERIFIED ≠ CURRENT ACTIVE BUSINESS."""
        # These are separate facts — verified identity doesn't mean active status
        assert StatusVerificationOutcome.VERIFIED != AuthoritativeBusinessStatus.ACTIVE

    def test_deregistered_is_distinct_from_failed(self):
        """PROOF: DEREGISTERED is a business state, not a technical failure."""
        assert AuthoritativeBusinessStatus.DEREGISTERED != StatusVerificationOutcome.FAILED

    def test_evidence_is_frozen(self):
        evidence = StatusVerificationEvidence(
            id=uuid.uuid4(),
            verification_case_id=uuid.uuid4(),
            business_id=uuid.uuid4(),
            provider="test",
            outcome=StatusVerificationOutcome.VERIFIED,
            authoritative_status=AuthoritativeBusinessStatus.ACTIVE,
        )
        with pytest.raises(AttributeError):
            evidence.authoritative_status = AuthoritativeBusinessStatus.INACTIVE
