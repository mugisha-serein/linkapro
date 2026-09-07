"""Tests for RDB validation domain models."""

import uuid
import pytest
from domain.documents.rdb_validation import (
    ValidationRun,
    ValidationRunStatus,
    ValidationOutcome,
    FindingSeverity,
    FieldStatus,
    IdentityMatchResult,
    IdentityStrength,
    ValidationFinding,
    FieldValidationResult,
    IdentityComparisonResult,
)
from domain.documents.errors import (
    InvalidValidationRunTransition,
    ValidationRunValidationError,
)


class TestValidationRun:
    def test_lifecycle(self):
        run = ValidationRun(
            id=uuid.uuid4(),
            document_id=uuid.uuid4(),
            extraction_run_id=uuid.uuid4(),
        )
        assert run.status == ValidationRunStatus.PENDING

        run.start()
        assert run.status == ValidationRunStatus.RUNNING
        assert run.started_at is not None

        run.complete(ValidationOutcome.VALIDATED)
        assert run.status == ValidationRunStatus.COMPLETED
        assert run.overall_result == ValidationOutcome.VALIDATED
        assert run.completed_at is not None

    def test_fail_transition(self):
        run = ValidationRun(
            id=uuid.uuid4(),
            document_id=uuid.uuid4(),
            extraction_run_id=uuid.uuid4(),
        )
        run.start()
        run.fail("VALIDATION_ERROR", "test error")
        assert run.status == ValidationRunStatus.FAILED
        assert run.error_code == "VALIDATION_ERROR"

    def test_cannot_complete_from_pending(self):
        run = ValidationRun(
            id=uuid.uuid4(),
            document_id=uuid.uuid4(),
            extraction_run_id=uuid.uuid4(),
        )
        with pytest.raises(InvalidValidationRunTransition):
            run.complete(ValidationOutcome.VALIDATED)

    def test_cannot_start_from_completed(self):
        run = ValidationRun(
            id=uuid.uuid4(),
            document_id=uuid.uuid4(),
            extraction_run_id=uuid.uuid4(),
        )
        run.start()
        run.complete(ValidationOutcome.REJECTED)
        with pytest.raises(InvalidValidationRunTransition):
            run.start()

    def test_fail_requires_error_code(self):
        run = ValidationRun(
            id=uuid.uuid4(),
            document_id=uuid.uuid4(),
            extraction_run_id=uuid.uuid4(),
        )
        run.start()
        with pytest.raises(ValidationRunValidationError):
            run.fail("")


class TestValidationOutcome:
    def test_three_outcomes(self):
        assert len(ValidationOutcome) == 3
        assert ValidationOutcome.VALIDATED.value == "validated"
        assert ValidationOutcome.REQUIRES_REVIEW.value == "requires_review"
        assert ValidationOutcome.REJECTED.value == "rejected"


class TestFindingSeverity:
    def test_four_severities(self):
        assert len(FindingSeverity) == 4
        assert FindingSeverity.ERROR.value == "error"
        assert FindingSeverity.WARNING.value == "warning"
        assert FindingSeverity.REVIEW.value == "review"
        assert FindingSeverity.INFO.value == "info"


class TestFieldStatus:
    def test_six_statuses(self):
        assert len(FieldStatus) == 6


class TestIdentityComparison:
    def test_match_result(self):
        result = IdentityComparisonResult(
            result=IdentityMatchResult.MATCH,
            strength=IdentityStrength.STRONG,
            matched_fields=("registration_identifier", "legal_name"),
        )
        assert result.result == IdentityMatchResult.MATCH
        assert result.strength == IdentityStrength.STRONG

    def test_mismatch_result(self):
        result = IdentityComparisonResult(
            result=IdentityMatchResult.MISMATCH,
            mismatched_fields=("registration_identifier",),
        )
        assert result.result == IdentityMatchResult.MISMATCH
