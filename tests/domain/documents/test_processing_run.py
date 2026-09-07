"""Tests for ProcessingRun entity — lifecycle, immutability, and validation."""

import uuid

import pytest

from domain.documents.errors import (
    InvalidProcessingRunTransition,
    ProcessingRunValidationError,
)
from domain.documents.processing_run import (
    ProcessingRun,
    ProcessingRunStatus,
    ProcessingRunType,
    allowed_run_transitions,
    is_valid_run_transition,
)


# ── Fixtures ──────────────────────────────────────────────────────

def _make_run(**overrides) -> ProcessingRun:
    defaults = dict(
        id=uuid.uuid4(),
        document_id=uuid.uuid4(),
        run_type=ProcessingRunType.OCR,
    )
    defaults.update(overrides)
    return ProcessingRun(**defaults)


# ── Status tests ──────────────────────────────────────────────────

class TestProcessingRunStatus:
    def test_all_values(self):
        assert ProcessingRunStatus.PENDING.value == "pending"
        assert ProcessingRunStatus.RUNNING.value == "running"
        assert ProcessingRunStatus.COMPLETED.value == "completed"
        assert ProcessingRunStatus.FAILED.value == "failed"


class TestProcessingRunType:
    def test_ocr_value(self):
        assert ProcessingRunType.OCR.value == "ocr"


# ── State machine tests ──────────────────────────────────────────

class TestProcessingRunStateMachine:
    def test_pending_to_running(self):
        assert is_valid_run_transition(
            ProcessingRunStatus.PENDING, ProcessingRunStatus.RUNNING
        )

    def test_running_to_completed(self):
        assert is_valid_run_transition(
            ProcessingRunStatus.RUNNING, ProcessingRunStatus.COMPLETED
        )

    def test_running_to_failed(self):
        assert is_valid_run_transition(
            ProcessingRunStatus.RUNNING, ProcessingRunStatus.FAILED
        )

    def test_pending_to_completed_rejected(self):
        assert not is_valid_run_transition(
            ProcessingRunStatus.PENDING, ProcessingRunStatus.COMPLETED
        )

    def test_pending_to_failed_rejected(self):
        assert not is_valid_run_transition(
            ProcessingRunStatus.PENDING, ProcessingRunStatus.FAILED
        )

    def test_completed_is_terminal(self):
        assert allowed_run_transitions(ProcessingRunStatus.COMPLETED) == set()

    def test_failed_is_terminal(self):
        assert allowed_run_transitions(ProcessingRunStatus.FAILED) == set()

    def test_completed_to_running_rejected(self):
        assert not is_valid_run_transition(
            ProcessingRunStatus.COMPLETED, ProcessingRunStatus.RUNNING
        )

    def test_failed_to_completed_rejected(self):
        assert not is_valid_run_transition(
            ProcessingRunStatus.FAILED, ProcessingRunStatus.COMPLETED
        )


# ── Entity tests ─────────────────────────────────────────────────

class TestProcessingRun:
    def test_create_valid(self):
        run = _make_run()
        assert run.status == ProcessingRunStatus.PENDING
        assert run.attempt == 1
        assert run.error_code is None

    def test_start(self):
        run = _make_run()
        run.start()
        assert run.status == ProcessingRunStatus.RUNNING
        assert run.started_at is not None

    def test_complete(self):
        run = _make_run()
        run.start()
        run.complete()
        assert run.status == ProcessingRunStatus.COMPLETED
        assert run.completed_at is not None

    def test_fail(self):
        run = _make_run()
        run.start()
        run.fail("OCR_UNAVAILABLE", "Engine not found")
        assert run.status == ProcessingRunStatus.FAILED
        assert run.error_code == "OCR_UNAVAILABLE"
        assert run.error_message == "Engine not found"

    def test_cannot_start_from_completed(self):
        run = _make_run()
        run.start()
        run.complete()
        with pytest.raises(InvalidProcessingRunTransition):
            run.start()

    def test_cannot_complete_from_pending(self):
        run = _make_run()
        with pytest.raises(InvalidProcessingRunTransition):
            run.complete()

    def test_cannot_fail_from_pending(self):
        run = _make_run()
        with pytest.raises(InvalidProcessingRunTransition):
            run.fail("ERROR")

    def test_fail_requires_error_code(self):
        run = _make_run()
        run.start()
        with pytest.raises(ProcessingRunValidationError, match="error_code"):
            run.fail("")

    def test_attempt_must_be_positive(self):
        with pytest.raises(ProcessingRunValidationError, match="attempt"):
            _make_run(attempt=0)

    def test_string_coercion(self):
        run = _make_run(run_type="ocr", status="pending")
        assert run.run_type == ProcessingRunType.OCR
        assert run.status == ProcessingRunStatus.PENDING

    def test_full_lifecycle(self):
        run = _make_run()
        run.start()
        run.complete()
        assert run.status == ProcessingRunStatus.COMPLETED
        assert run.started_at is not None
        assert run.completed_at is not None
