"""ProcessingRun — represents one processing attempt for a Document.

A document may have multiple ProcessingRuns over time.  Each run is
an independent, immutable record of what happened during processing.

Increment 36 introduces the OCR run type.  Future increments will add
VALIDATION, REVIEW, etc.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum

from domain.shared.utils import utc_now

from .errors import InvalidProcessingRunTransition, ProcessingRunValidationError


class ProcessingRunType(str, Enum):
    """Controlled vocabulary of processing run types.

    Only values justified by actual current processing operations.
    """

    OCR = "ocr"


class ProcessingRunStatus(str, Enum):
    """Lifecycle states for a ProcessingRun.

    PENDING   — created, not yet started.
    RUNNING   — actively executing.
    COMPLETED — finished successfully with evidence persisted.
    FAILED    — terminated with a technical failure.
    """

    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


# ── Allowed transitions ────────────────────────────────────────────
_ALLOWED_RUN_TRANSITIONS: dict[ProcessingRunStatus, set[ProcessingRunStatus]] = {
    ProcessingRunStatus.PENDING: {ProcessingRunStatus.RUNNING},
    ProcessingRunStatus.RUNNING: {
        ProcessingRunStatus.COMPLETED,
        ProcessingRunStatus.FAILED,
    },
    ProcessingRunStatus.COMPLETED: set(),  # terminal
    ProcessingRunStatus.FAILED: set(),  # terminal
}


def is_valid_run_transition(
    current: ProcessingRunStatus, target: ProcessingRunStatus
) -> bool:
    """Return True if *target* is reachable from *current*."""
    return target in _ALLOWED_RUN_TRANSITIONS.get(current, set())


def allowed_run_transitions(current: ProcessingRunStatus) -> set[ProcessingRunStatus]:
    """Return the set of states reachable from *current*."""
    return set(_ALLOWED_RUN_TRANSITIONS.get(current, set()))


@dataclass
class ProcessingRun:
    """ProcessingRun aggregate root.

    Lifecycle transitions MUST go through explicit domain methods:
        run.start()
        run.complete()
        run.fail(error_code, error_message)

    Direct ``run.status = ...`` is forbidden.

    ProcessingRun is immutable after completion/failure.  A new processing
    attempt creates a NEW ProcessingRun, never reusing an old one.
    """

    id: uuid.UUID
    document_id: uuid.UUID
    run_type: ProcessingRunType
    status: ProcessingRunStatus = ProcessingRunStatus.PENDING
    attempt: int = 1
    extractor_name: str | None = None
    extractor_version: str | None = None
    language: str | None = None
    error_code: str | None = None
    error_message: str | None = None
    metadata: dict | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime = field(default_factory=utc_now)
    updated_at: datetime = field(default_factory=utc_now)

    def __post_init__(self) -> None:
        if isinstance(self.run_type, str):
            object.__setattr__(
                self, "run_type", ProcessingRunType(self.run_type)
            )
        if isinstance(self.status, str):
            object.__setattr__(
                self, "status", ProcessingRunStatus(self.status)
            )
        self._validate()

    def _validate(self) -> None:
        if self.attempt < 1:
            raise ProcessingRunValidationError("attempt must be >= 1")

    def start(self) -> None:
        """Transition PENDING → RUNNING."""
        self._transition_to(ProcessingRunStatus.RUNNING)
        object.__setattr__(self, "started_at", utc_now())

    def complete(self) -> None:
        """Transition RUNNING → COMPLETED."""
        self._transition_to(ProcessingRunStatus.COMPLETED)
        object.__setattr__(self, "completed_at", utc_now())

    def fail(self, error_code: str, error_message: str | None = None) -> None:
        """Transition RUNNING → FAILED."""
        if not error_code:
            raise ProcessingRunValidationError("error_code must not be empty")
        self._transition_to(ProcessingRunStatus.FAILED)
        object.__setattr__(self, "error_code", error_code)
        object.__setattr__(self, "error_message", error_message)

    def _transition_to(self, target: ProcessingRunStatus) -> None:
        if not is_valid_run_transition(self.status, target):
            raise InvalidProcessingRunTransition(
                f"Cannot transition ProcessingRun from {self.status.value!r} "
                f"to {target.value!r}."
            )
        object.__setattr__(self, "status", target)
        object.__setattr__(self, "updated_at", utc_now())
