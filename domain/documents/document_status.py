"""Document status — lifecycle states for the Document aggregate.

Increment 34 implements foundation states.
Increment 35 adds EXTRACTED as the processing-completion checkpoint.
Future states (VALIDATED, REVIEWED, VERIFIED, REJECTED) will be
added in later increments.
"""

from enum import Enum


class DocumentStatus(str, Enum):
    """Lifecycle states for a Document.

    Foundation states (Increment 34):
        UPLOADED   — file bytes are stored and SHA-256 computed.
        QUEUED     — document is scheduled for processing.
        PROCESSING — a worker is actively processing the document.
        FAILED     — processing failed terminally.

    Processing checkpoint (Increment 35):
        EXTRACTED  — processing infrastructure completed successfully:
                     storage access verified, SHA-256 integrity confirmed,
                     file readability validated.  The document is ready
                     for the OCR/extraction pipeline in a later increment.

    Future states will extend this enum in later increments.
    """

    UPLOADED = "uploaded"
    QUEUED = "queued"
    PROCESSING = "processing"
    EXTRACTED = "extracted"
    FAILED = "failed"


# ── Allowed transitions ────────────────────────────────────────────
# Source state → set of allowed target states.
_ALLOWED_TRANSITIONS: dict[DocumentStatus, set[DocumentStatus]] = {
    DocumentStatus.UPLOADED: {DocumentStatus.QUEUED},
    DocumentStatus.QUEUED: {DocumentStatus.PROCESSING},
    DocumentStatus.PROCESSING: {DocumentStatus.EXTRACTED, DocumentStatus.FAILED},
    DocumentStatus.EXTRACTED: set(),  # terminal — OCR pipeline picks up here
    DocumentStatus.FAILED: set(),  # terminal
}


def is_valid_transition(current: DocumentStatus, target: DocumentStatus) -> bool:
    """Return True if *target* is reachable from *current*."""
    return target in _ALLOWED_TRANSITIONS.get(current, set())


def allowed_transitions(current: DocumentStatus) -> set[DocumentStatus]:
    """Return the set of states reachable from *current*."""
    return set(_ALLOWED_TRANSITIONS.get(current, set()))
