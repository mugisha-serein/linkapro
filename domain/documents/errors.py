"""Domain errors for the Documents bounded context."""


# ── Processing failure codes ───────────────────────────────────────
# These are machine-readable codes used in failure_reason and events.
PROCESSING_FAILURE_CODES = (
    "DOCUMENT_INTEGRITY_MISMATCH",
    "STORAGE_UNAVAILABLE",
    "DOCUMENT_READ_FAILURE",
    "PROCESSING_EXCEPTION",
    "PROCESSING_RETRY_EXHAUSTED",
)

# ── OCR-specific failure codes ─────────────────────────────────────
# Transient codes (safe to retry).
OCR_RETRYABLE_FAILURE_CODES = (
    "OCR_UNAVAILABLE",
    "OCR_TIMEOUT",
    "OCR_ENGINE_ERROR",
    "PDF_RENDER_ERROR",
)

# Permanent codes (do NOT retry).
OCR_PERMANENT_FAILURE_CODES = (
    "DOCUMENT_INTEGRITY_MISMATCH",
    "OCR_UNSUPPORTED_FORMAT",
    "OCR_UNSUPPORTED_LANGUAGE",
    "DOCUMENT_READ_ERROR",
    "OCR_RESULT_PERSISTENCE_ERROR",
)


class DocumentError(Exception):
    """Base class for document-domain exceptions."""


class InvalidDocumentTransition(DocumentError):
    """Raised when a lifecycle state transition is not permitted."""


class DocumentIntegrityError(DocumentError):
    """Raised when document integrity checks fail (e.g. hash mismatch)."""


class DocumentValidationError(DocumentError):
    """Raised when document creation data fails domain validation."""


class DocumentNotFoundError(DocumentError):
    """Raised when a requested document does not exist."""


class DocumentAuthorizationError(DocumentError):
    """Raised when an actor is not authorized to perform the requested operation."""


class InvalidProcessingRunTransition(DocumentError):
    """Raised when a ProcessingRun lifecycle transition is not permitted."""


class ProcessingRunValidationError(DocumentError):
    """Raised when ProcessingRun data fails domain validation."""


class OCREngineError(DocumentError):
    """Raised when the OCR engine fails during extraction."""


class OCRTimeoutError(DocumentError):
    """Raised when OCR processing times out."""


class InvalidExtractionRunTransition(DocumentError):
    """Raised when an ExtractionRun lifecycle transition is not permitted."""


class ExtractionRunValidationError(DocumentError):
    """Raised when ExtractionRun data fails domain validation."""


class RDBClassificationError(DocumentError):
    """Raised when certificate classification fails."""


class InvalidValidationRunTransition(DocumentError):
    """Raised when a ValidationRun lifecycle transition is not permitted."""


class ValidationRunValidationError(DocumentError):
    """Raised when ValidationRun data fails domain validation."""


# ── Review workflow errors ─────────────────────────────────────────

class InvalidReviewTransition(DocumentError):
    """Raised when a ReviewCase lifecycle transition is not permitted."""


class ReviewCaseNotFound(DocumentError):
    """Raised when a requested review case does not exist."""


class ReviewCaseAlreadyDecided(DocumentError):
    """Raised when attempting to decide an already-decided review case."""


class ReviewCaseNotAssigned(DocumentError):
    """Raised when the review case has no assigned reviewer."""


class ReviewerNotAuthorized(DocumentError):
    """Raised when the actor is not authorized as a reviewer."""


class ReviewCorrectionValidationFailed(DocumentError):
    """Raised when reviewer corrections fail validation."""


class ConcurrentReviewModification(DocumentError):
    """Raised when a concurrent modification is detected."""


# ── Official RDB verification errors ───────────────────────────────

class InvalidVerificationTransition(DocumentError):
    """Raised when a VerificationCase lifecycle transition is not permitted."""


class VerificationAlreadyCompleted(DocumentError):
    """Raised when attempting to modify an already-completed verification."""


class VerificationNotConfigured(DocumentError):
    """Raised when the RDB verification integration is not configured."""


class VerificationProviderError(DocumentError):
    """Raised when the RDB verification provider returns an error."""


# ── Business Profile Promotion errors ──────────────────────────────

class InvalidPromotionTransition(DocumentError):
    """Raised when a Promotion lifecycle transition is not permitted."""


class PromotionAlreadyApplied(DocumentError):
    """Raised when promotion has already been applied for this evidence."""


class PromotionConflict(DocumentError):
    """Raised when a promotion identity conflict is detected."""


class PromotionNotEligible(DocumentError):
    """Raised when verification evidence is not eligible for promotion."""


class NoEligibleVerifiedEvidence(DocumentError):
    """Raised when no VERIFIED evidence exists for the document."""
