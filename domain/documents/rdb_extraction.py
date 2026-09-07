"""RDB extraction domain models — ExtractionRun, candidate data, field evidence.

Increment 37 introduces the structured extraction layer that produces
candidate RDB business-registration data from OCR evidence.

All extracted values are CANDIDATE DATA derived from OCR.  They are
NEVER verified business truth.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum

from domain.shared.utils import utc_now

from .errors import InvalidExtractionRunTransition, ExtractionRunValidationError
from .rdb_certificate import RDBCertificateFamily


class ExtractionRunStatus(str, Enum):
    """Lifecycle states for an ExtractionRun."""

    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


_ALLOWED_EXTRACTION_TRANSITIONS: dict[
    ExtractionRunStatus, set[ExtractionRunStatus]
] = {
    ExtractionRunStatus.PENDING: {ExtractionRunStatus.RUNNING},
    ExtractionRunStatus.RUNNING: {
        ExtractionRunStatus.COMPLETED,
        ExtractionRunStatus.FAILED,
    },
    ExtractionRunStatus.COMPLETED: set(),
    ExtractionRunStatus.FAILED: set(),
}


def is_valid_extraction_transition(
    current: ExtractionRunStatus, target: ExtractionRunStatus
) -> bool:
    return target in _ALLOWED_EXTRACTION_TRANSITIONS.get(current, set())


@dataclass(frozen=True)
class FieldEvidence:
    """Evidence for a single extracted field value.

    Immutable.  Preserves provenance: where the value came from,
    which page, which bounding box, what confidence.
    """

    field_name: str
    raw_value: str | None
    candidate_value: str | None
    confidence: float | None = None
    page_number: int | None = None
    bounding_box: tuple[int, int, int, int] | None = None  # (x, y, w, h)
    source_text: str = ""
    source_region_reference: str = ""
    extraction_method: str = "label_value_pair"
    extractor_version: str = ""
    is_ambiguous: bool = False


@dataclass(frozen=True)
class ResponsiblePersonCandidate:
    """Candidate responsible person data."""

    role: str | None = None
    full_name: str | None = None
    identity_document_type: str | None = None
    identity_document_number: str | None = None


@dataclass(frozen=True)
class ParentCompanyCandidate:
    """Candidate parent company data (foreign companies)."""

    parent_company_name: str | None = None
    parent_company_incorporation_country: str | None = None
    parent_company_address: str | None = None
    parent_company_registration_identifier: str | None = None


@dataclass(frozen=True)
class BusinessActivityCandidate:
    """Candidate business activity data."""

    code: str | None = None
    description: str | None = None
    activity_date: str | None = None
    is_main: bool = False


@dataclass(frozen=True)
class RDBRegistrationCandidate:
    """Structured candidate RDB registration data.

    This is the output of the extraction layer.  It is NOT the
    LinkaPro business entity.  It is candidate data that must be
    validated before use.
    """

    certificate_family: RDBCertificateFamily | None = None
    classification_confidence: float | None = None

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
    responsible_person: ResponsiblePersonCandidate | None = None

    # Parent company (foreign)
    parent_company: ParentCompanyCandidate | None = None

    # Activities
    business_activities: tuple[BusinessActivityCandidate, ...] = ()

    # Evidence per field
    field_evidence: tuple[FieldEvidence, ...] = ()

    # Warnings
    warnings: tuple[str, ...] = ()


@dataclass
class ExtractionRun:
    """ExtractionRun — represents one RDB extraction attempt.

    A document may have multiple ExtractionRuns (e.g. different
    extractor versions).  Each run is an independent record.

    Lifecycle: PENDING → RUNNING → COMPLETED | FAILED
    """

    id: uuid.UUID
    document_id: uuid.UUID
    processing_run_id: uuid.UUID
    certificate_family: RDBCertificateFamily | None = None
    classification_confidence: float | None = None
    extractor_name: str | None = None
    extractor_version: str | None = None
    status: ExtractionRunStatus = ExtractionRunStatus.PENDING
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
                self, "status", ExtractionRunStatus(self.status)
            )
        if isinstance(self.certificate_family, str) and self.certificate_family:
            object.__setattr__(
                self, "certificate_family",
                RDBCertificateFamily(self.certificate_family)
            )

    def start(self) -> None:
        """Transition PENDING → RUNNING."""
        if not is_valid_extraction_transition(
            self.status, ExtractionRunStatus.RUNNING
        ):
            raise InvalidExtractionRunTransition(
                f"Cannot transition ExtractionRun from {self.status.value!r} "
                f"to running."
            )
        object.__setattr__(self, "status", ExtractionRunStatus.RUNNING)
        object.__setattr__(self, "started_at", utc_now())
        object.__setattr__(self, "updated_at", utc_now())

    def complete(self) -> None:
        """Transition RUNNING → COMPLETED."""
        if not is_valid_extraction_transition(
            self.status, ExtractionRunStatus.COMPLETED
        ):
            raise InvalidExtractionRunTransition(
                f"Cannot transition ExtractionRun from {self.status.value!r} "
                f"to completed."
            )
        object.__setattr__(self, "status", ExtractionRunStatus.COMPLETED)
        object.__setattr__(self, "completed_at", utc_now())
        object.__setattr__(self, "updated_at", utc_now())

    def fail(self, error_code: str, error_message: str | None = None) -> None:
        """Transition RUNNING → FAILED."""
        if not error_code:
            raise ExtractionRunValidationError("error_code must not be empty")
        if not is_valid_extraction_transition(
            self.status, ExtractionRunStatus.FAILED
        ):
            raise InvalidExtractionRunTransition(
                f"Cannot transition ExtractionRun from {self.status.value!r} "
                f"to failed."
            )
        object.__setattr__(self, "status", ExtractionRunStatus.FAILED)
        object.__setattr__(self, "error_code", error_code)
        object.__setattr__(self, "error_message", error_message)
        object.__setattr__(self, "updated_at", utc_now())
