import uuid

from django.db import models
from django.utils import timezone

from interface.events.models import Event
from interface.identity.models import User



class ExportJob(models.Model):
    class ExportType(models.TextChoices):
        EVENT_BRIEF = "event_brief"
        TIMELINE = "timeline"
        BUDGET = "budget"
        GUEST_LIST = "guest_list"

    class Status(models.TextChoices):
        PENDING = "pending"
        PROCESSING = "processing"
        COMPLETED = "completed"
        FAILED = "failed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    event = models.ForeignKey(
        Event, on_delete=models.CASCADE, related_name="export_jobs"
    )
    requested_by = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="export_jobs"
    )
    export_type = models.CharField(max_length=20, choices=ExportType.choices)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.PENDING
    )
    file_url = models.URLField(blank=True, null=True)
    error_message = models.TextField(blank=True, null=True)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.export_type} for {self.event.name} ({self.status})"


class DocumentDomainEventOutbox(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        PROCESSING = "processing", "Processing"
        PUBLISHED = "published", "Published"
        FAILED = "failed", "Failed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4)
    event_id = models.UUIDField(unique=True)
    aggregate_id = models.UUIDField(db_index=True)
    aggregate_version = models.PositiveIntegerField(default=0)
    event_type = models.CharField(max_length=120)
    payload = models.JSONField(default=dict)
    occurred_at = models.DateTimeField()
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.PENDING
    )
    attempts = models.PositiveIntegerField(default=0)
    last_error = models.TextField(blank=True, null=True)
    next_attempt_at = models.DateTimeField(null=True, blank=True)
    published_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(
                fields=["status", "next_attempt_at"], name="docs_event_status_next_idx"
            ),
            models.Index(
                fields=["aggregate_id", "aggregate_version"],
                name="docs_event_aggregate_idx",
            ),
        ]


class CanonicalDocument(models.Model):
    """NEW canonical persistence model for the Document aggregate.

    This is separate from the legacy VerificationDocument in
    interface/vendors/models.py.  The legacy model is PRESERVED
    and NOT modified in this increment.
    """

    class Status(models.TextChoices):
        UPLOADED = "uploaded", "Uploaded"
        QUEUED = "queued", "Queued"
        PROCESSING = "processing", "Processing"
        EXTRACTED = "extracted", "Extracted"
        FAILED = "failed", "Failed"

    class DocumentType(models.TextChoices):
        BUSINESS_REGISTRATION = "business_registration", "Business Registration"
        TAX_CERTIFICATE = "tax_certificate", "Tax Certificate"
        TRADE_LICENSE = "trade_license", "Trade License"
        OWNER_ID = "owner_id", "Owner ID"
        OTHER = "other", "Other"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner_id = models.UUIDField(
        db_index=True,
        help_text="UUID of the owning business/vendor entity.",
    )
    document_type = models.CharField(
        max_length=40,
        choices=DocumentType.choices,
    )
    original_filename = models.CharField(max_length=255)
    mime_type = models.CharField(max_length=100)
    file_size = models.PositiveIntegerField()
    storage_reference = models.CharField(
        max_length=500,
        help_text="Opaque storage reference (e.g. Cloudinary public_id).",
    )
    sha256 = models.CharField(
        max_length=64,
        db_index=True,
        help_text="SHA-256 hex digest of the original file bytes.",
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.UPLOADED,
        db_index=True,
    )
    failure_reason = models.TextField(blank=True, null=True)
    # Processing tracking fields (Increment 35)
    processing_job_id = models.UUIDField(
        null=True,
        blank=True,
        help_text="Unique identifier for a processing attempt.",
    )
    processing_started_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text="Timestamp when processing began.",
    )
    extracted_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text="Timestamp when processing completed successfully.",
    )
    # OCR tracking (Increment 36)
    current_processing_run_id = models.UUIDField(
        null=True,
        blank=True,
        help_text="ID of the current/most-recent ProcessingRun.",
    )
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "documents_canonicaldocument"
        managed = True
        indexes = [
            models.Index(fields=["owner_id", "status"], name="cdoc_owner_status_idx"),
            models.Index(fields=["owner_id", "sha256"], name="cdoc_owner_hash_idx"),
            models.Index(fields=["status", "created_at"], name="cdoc_status_created_idx"),
        ]

    def __str__(self) -> str:
        return f"{self.document_type} ({self.status}) for owner {self.owner_id}"


class ProcessingRun(models.Model):
    """One processing attempt for a Document.

    A document may have multiple ProcessingRuns.  Each run is an
    independent record of what happened during processing.
    Historical runs are immutable evidence.
    """

    class RunType(models.TextChoices):
        OCR = "ocr", "OCR"

    class RunStatus(models.TextChoices):
        PENDING = "pending", "Pending"
        RUNNING = "running", "Running"
        COMPLETED = "completed", "Completed"
        FAILED = "failed", "Failed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    document_id = models.UUIDField(
        db_index=True,
        help_text="UUID of the canonical document being processed.",
    )
    run_type = models.CharField(
        max_length=20,
        choices=RunType.choices,
    )
    status = models.CharField(
        max_length=20,
        choices=RunStatus.choices,
        default=RunStatus.PENDING,
        db_index=True,
    )
    attempt = models.PositiveIntegerField(default=1)
    extractor_name = models.CharField(max_length=100, blank=True, null=True)
    extractor_version = models.CharField(max_length=50, blank=True, null=True)
    language = models.CharField(max_length=20, blank=True, null=True)
    error_code = models.CharField(max_length=100, blank=True, null=True)
    error_message = models.TextField(blank=True, null=True)
    metadata = models.JSONField(default=dict, blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "documents_processingrun"
        managed = True
        indexes = [
            models.Index(
                fields=["document_id", "status"],
                name="prun_doc_status_idx",
            ),
            models.Index(
                fields=["document_id", "run_type"],
                name="prun_doc_type_idx",
            ),
        ]

    def __str__(self) -> str:
        return f"ProcessingRun {self.run_type} ({self.status}) for doc {self.document_id}"


class OCREvidence(models.Model):
    """OCR evidence — immutable record of OCR extraction results.

    Once created for a completed ProcessingRun, this record must
    never be mutated.  New OCR output creates new evidence.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    processing_run_id = models.UUIDField(
        unique=True,
        db_index=True,
        help_text="UUID of the ProcessingRun this evidence belongs to.",
    )
    document_id = models.UUIDField(
        db_index=True,
        help_text="UUID of the canonical document.",
    )
    engine = models.CharField(
        max_length=50,
        help_text="OCR engine name (e.g. tesseract).",
    )
    engine_version = models.CharField(
        max_length=50,
        help_text="OCR engine version.",
    )
    language = models.CharField(
        max_length=20,
        help_text="OCR language code.",
    )
    raw_text = models.TextField(
        help_text="Full concatenated raw OCR text.",
    )
    pages = models.JSONField(
        default=list,
        help_text="Structured page data with regions and coordinates.",
    )
    metadata = models.JSONField(
        default=dict,
        help_text="Extractor metadata (mime_type, pages_processed, etc.).",
    )
    warnings = models.JSONField(
        default=list,
        help_text="Processing warnings.",
    )
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "documents_ocr_evidence"
        managed = True
        indexes = [
            models.Index(
                fields=["document_id"],
                name="ocr_evidence_doc_idx",
            ),        ]

    def __str__(self) -> str:
        return f"OCREvidence for run {self.processing_run_id} ({self.engine})"


class ExtractionRun(models.Model):
    """One RDB extraction attempt for a Document.

    Separate from ProcessingRun(OCR).  An ExtractionRun consumes
    OCR evidence and produces candidate registration data.
    Historical runs are preserved for audit.
    """

    class RunStatus(models.TextChoices):
        PENDING = "pending", "Pending"
        RUNNING = "running", "Running"
        COMPLETED = "completed", "Completed"
        FAILED = "failed", "Failed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    document_id = models.UUIDField(
        db_index=True,
        help_text="UUID of the canonical document.",
    )
    processing_run_id = models.UUIDField(
        db_index=True,
        help_text="UUID of the ProcessingRun (OCR) this extraction consumed.",
    )
    certificate_family = models.CharField(
        max_length=30,
        blank=True,
        null=True,
        help_text="Classified certificate family.",
    )
    classification_confidence = models.FloatField(
        blank=True,
        null=True,
    )
    extractor_name = models.CharField(max_length=100, blank=True, null=True)
    extractor_version = models.CharField(max_length=50, blank=True, null=True)
    status = models.CharField(
        max_length=20,
        choices=RunStatus.choices,
        default=RunStatus.PENDING,
        db_index=True,
    )
    error_code = models.CharField(max_length=100, blank=True, null=True)
    error_message = models.TextField(blank=True, null=True)
    metadata = models.JSONField(default=dict, blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "documents_extractionrun"
        managed = True
        indexes = [
            models.Index(
                fields=["document_id", "status"],
                name="erun_doc_status_idx",
            ),
            models.Index(
                fields=["processing_run_id"],
                name="erun_proc_run_idx",
            ),
        ]

    def __str__(self) -> str:
        return f"ExtractionRun ({self.status}) for doc {self.document_id}"


class RDBExtractionCandidate(models.Model):
    """Candidate RDB registration data extracted from OCR evidence.

    This is derived candidate data, NOT verified business truth.
    Immutable once created for a completed ExtractionRun.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    extraction_run_id = models.UUIDField(
        unique=True,
        db_index=True,
        help_text="UUID of the ExtractionRun.",
    )
    document_id = models.UUIDField(db_index=True)
    processing_run_id = models.UUIDField(db_index=True)
    certificate_family = models.CharField(max_length=30, blank=True, null=True)
    classification_confidence = models.FloatField(blank=True, null=True)
    # Registration identity
    legal_name = models.CharField(max_length=500, blank=True, null=True)
    business_name = models.CharField(max_length=500, blank=True, null=True)
    registration_identifier = models.CharField(max_length=200, blank=True, null=True)
    registration_date = models.CharField(max_length=100, blank=True, null=True)
    issue_date = models.CharField(max_length=100, blank=True, null=True)
    printing_date = models.CharField(max_length=100, blank=True, null=True)
    category = models.CharField(max_length=200, blank=True, null=True)
    legal_form = models.CharField(max_length=200, blank=True, null=True)
    registered_address = models.TextField(blank=True, null=True)
    phone = models.CharField(max_length=100, blank=True, null=True)
    email = models.CharField(max_length=200, blank=True, null=True)
    po_box = models.CharField(max_length=200, blank=True, null=True)
    responsible_person = models.JSONField(blank=True, null=True)
    parent_company = models.JSONField(blank=True, null=True)
    business_activities = models.JSONField(default=list, blank=True)
    warnings = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "documents_rdb_extraction_candidate"
        managed = True
        indexes = [
            models.Index(
                fields=["document_id"],
                name="rcand_doc_idx",
            ),
        ]

    def __str__(self) -> str:
        return f"RDBCandidate ({self.certificate_family}) for doc {self.document_id}"


class RDBFieldEvidence(models.Model):
    """Evidence for a single extracted RDB field value.

    Preserves provenance: where the value came from, which page,
    which bounding box, what confidence.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    extraction_run_id = models.UUIDField(db_index=True)
    document_id = models.UUIDField(db_index=True)
    field_name = models.CharField(max_length=100, db_index=True)
    raw_value = models.TextField(blank=True, null=True)
    candidate_value = models.TextField(blank=True, null=True)
    confidence = models.FloatField(blank=True, null=True)
    page_number = models.IntegerField(blank=True, null=True)
    bounding_box = models.JSONField(blank=True, null=True)
    source_text = models.TextField(blank=True, default="")
    source_region_reference = models.CharField(max_length=200, blank=True, default="")
    extraction_method = models.CharField(max_length=50, default="label_value_pair")
    extractor_version = models.CharField(max_length=50, default="")
    is_ambiguous = models.BooleanField(default=False)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "documents_rdb_field_evidence"
        managed = True
        indexes = [
            models.Index(
                fields=["extraction_run_id", "field_name"],
                name="rfe_run_field_idx",
            ),
            models.Index(
                fields=["document_id"],
                name="rfe_doc_idx",
            ),
        ]

    def __str__(self) -> str:
        return f"RDBFieldEvidence ({self.field_name}) for run {self.extraction_run_id}"


class ValidationRun(models.Model):
    """One validation attempt for an extracted RDB candidate.

    A document may have multiple ValidationRuns (e.g. different
    validator versions).  Historical runs are preserved.
    """

    class RunStatus(models.TextChoices):
        PENDING = "pending", "Pending"
        RUNNING = "running", "Running"
        COMPLETED = "completed", "Completed"
        FAILED = "failed", "Failed"

    class OverallResult(models.TextChoices):
        VALIDATED = "validated", "Validated"
        REQUIRES_REVIEW = "requires_review", "Requires Review"
        REJECTED = "rejected", "Rejected"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    document_id = models.UUIDField(db_index=True)
    extraction_run_id = models.UUIDField(db_index=True)
    status = models.CharField(
        max_length=20,
        choices=RunStatus.choices,
        default=RunStatus.PENDING,
        db_index=True,
    )
    validator_name = models.CharField(max_length=100, blank=True, null=True)
    validator_version = models.CharField(max_length=50, blank=True, null=True)
    overall_result = models.CharField(
        max_length=20,
        choices=OverallResult.choices,
        blank=True,
        null=True,
    )
    error_code = models.CharField(max_length=100, blank=True, null=True)
    error_message = models.TextField(blank=True, null=True)
    metadata = models.JSONField(default=dict, blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "documents_validationrun"
        managed = True
        indexes = [
            models.Index(
                fields=["document_id", "status"],
                name="vrun_doc_status_idx",
            ),
            models.Index(
                fields=["extraction_run_id"],
                name="vrun_ext_run_idx",
            ),
        ]

    def __str__(self) -> str:
        return f"ValidationRun ({self.status}) for doc {self.document_id}"


class ValidationFinding(models.Model):
    """A single validation finding with structured evidence."""

    class Severity(models.TextChoices):
        ERROR = "error", "Error"
        WARNING = "warning", "Warning"
        REVIEW = "review", "Review"
        INFO = "info", "Info"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    validation_run_id = models.UUIDField(db_index=True)
    document_id = models.UUIDField(db_index=True)
    extraction_run_id = models.UUIDField()
    field = models.CharField(max_length=100)
    code = models.CharField(max_length=100)
    severity = models.CharField(max_length=20, choices=Severity.choices)
    message = models.TextField()
    actual_value = models.TextField(blank=True, null=True)
    expected_rule = models.CharField(max_length=200, blank=True, default="")
    evidence_reference = models.CharField(max_length=200, blank=True, default="")
    requires_review = models.BooleanField(default=False)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "documents_validation_finding"
        managed = True
        indexes = [
            models.Index(
                fields=["validation_run_id", "severity"],
                name="vf_run_severity_idx",
            ),
            models.Index(
                fields=["document_id"],
                name="vf_doc_idx",
            ),
        ]

    def __str__(self) -> str:
        return f"ValidationFinding ({self.code}) for run {self.validation_run_id}"


class ValidationFieldResult(models.Model):
    """Validation result for a single field."""

    class FieldStatus(models.TextChoices):
        VALID = "valid", "Valid"
        INVALID = "invalid", "Invalid"
        MISSING = "missing", "Missing"
        NOT_APPLICABLE = "not_applicable", "Not Applicable"
        AMBIGUOUS = "ambiguous", "Ambiguous"
        REQUIRES_REVIEW = "requires_review", "Requires Review"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    validation_run_id = models.UUIDField(db_index=True)
    document_id = models.UUIDField(db_index=True)
    extraction_run_id = models.UUIDField()
    field = models.CharField(max_length=100)
    status = models.CharField(max_length=20, choices=FieldStatus.choices)
    candidate_value = models.TextField(blank=True, null=True)
    normalized_comparison_value = models.TextField(blank=True, null=True)
    confidence = models.FloatField(blank=True, null=True)
    evidence_reference = models.CharField(max_length=200, blank=True, default="")
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "documents_validation_field_result"
        managed = True
        indexes = [
            models.Index(
                fields=["validation_run_id", "field"],
                name="vfr_run_field_idx",
            ),
        ]

    def __str__(self) -> str:
        return f"ValidationFieldResult ({self.field}) for run {self.validation_run_id}"


class ReviewCase(models.Model):
    """ReviewCase — aggregate for the human review workflow.

    Created when validation produces REQUIRES_REVIEW.
    Lifecycle: OPEN → ASSIGNED → IN_REVIEW → DECIDED → CLOSED
    """

    class ReviewStatus(models.TextChoices):
        OPEN = "open", "Open"
        ASSIGNED = "assigned", "Assigned"
        IN_REVIEW = "in_review", "In Review"
        DECIDED = "decided", "Decided"
        CLOSED = "closed", "Closed"
        CANCELLED = "cancelled", "Cancelled"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    document_id = models.UUIDField(db_index=True)
    validation_run_id = models.UUIDField(
        unique=True,
        db_index=True,
        help_text="One active review case per validation run.",
    )
    extraction_run_id = models.UUIDField(db_index=True)
    processing_run_id = models.UUIDField(db_index=True)
    status = models.CharField(
        max_length=20,
        choices=ReviewStatus.choices,
        default=ReviewStatus.OPEN,
        db_index=True,
    )
    assigned_reviewer_id = models.UUIDField(
        null=True,
        blank=True,
        db_index=True,
    )
    assigned_at = models.DateTimeField(null=True, blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "documents_reviewcase"
        managed = True
        indexes = [
            models.Index(
                fields=["status", "created_at"],
                name="rcase_status_created_idx",
            ),
            models.Index(
                fields=["assigned_reviewer_id", "status"],
                name="rcase_reviewer_status_idx",
            ),
            models.Index(
                fields=["document_id"],
                name="rcase_doc_idx",
            ),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["validation_run_id"],
                condition=models.Q(status__in=["open", "assigned", "in_review"]),
                name="rcase_active_per_vrun",
            ),
        ]

    def __str__(self) -> str:
        return f"ReviewCase ({self.status}) for doc {self.document_id}"


class ReviewDecision(models.Model):
    """An immutable review decision record.  Append-only."""

    class DecisionType(models.TextChoices):
        APPROVE = "approve", "Approve"
        CORRECT_AND_APPROVE = "correct_and_approve", "Correct and Approve"
        REJECT = "reject", "Reject"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    review_case_id = models.UUIDField(
        db_index=True,
        help_text="UUID of the ReviewCase.",
    )
    reviewer_id = models.UUIDField(
        db_index=True,
        help_text="UUID of the reviewer who made this decision.",
    )
    decision_type = models.CharField(
        max_length=30,
        choices=DecisionType.choices,
    )
    reason = models.TextField(blank=True, default="")
    notes = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "documents_review_decision"
        managed = True
        indexes = [
            models.Index(
                fields=["review_case_id"],
                name="rdec_case_idx",
            ),
            models.Index(
                fields=["reviewer_id"],
                name="rdec_reviewer_idx",
            ),
        ]

    def __str__(self) -> str:
        return f"ReviewDecision ({self.decision_type}) for case {self.review_case_id}"


class ReviewCorrection(models.Model):
    """A single field correction made by a reviewer.  Append-only."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    decision_id = models.UUIDField(
        db_index=True,
        help_text="UUID of the ReviewDecision.",
    )
    review_case_id = models.UUIDField(db_index=True)
    field_name = models.CharField(max_length=100)
    original_candidate_value = models.TextField(blank=True, null=True)
    corrected_value = models.TextField(blank=True, null=True)
    reason = models.TextField(blank=True, default="")
    evidence_reference = models.CharField(max_length=200, blank=True, default="")
    reviewer_id = models.UUIDField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "documents_review_correction"
        managed = True
        indexes = [
            models.Index(
                fields=["decision_id"],
                name="rcorr_decision_idx",
            ),
            models.Index(
                fields=["review_case_id"],
                name="rcorr_case_idx",
            ),
        ]

    def __str__(self) -> str:
        return f"ReviewCorrection ({self.field_name}) for decision {self.decision_id}"


class ResolvedRDBCandidate(models.Model):
    """Post-review resolved candidate data.

    Represents: automatic extraction + review corrections.
    Immutable once created for a completed review decision.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    source_candidate_id = models.UUIDField(
        db_index=True,
        help_text="UUID of the original RDBExtractionCandidate.",
    )
    review_case_id = models.UUIDField(
        unique=True,
        db_index=True,
        help_text="UUID of the ReviewCase.",
    )
    review_decision_id = models.UUIDField(
        db_index=True,
        help_text="UUID of the ReviewDecision.",
    )
    document_id = models.UUIDField(db_index=True)
    certificate_family = models.CharField(max_length=30, blank=True, null=True)
    # Registration identity
    legal_name = models.CharField(max_length=500, blank=True, null=True)
    registration_identifier = models.CharField(max_length=200, blank=True, null=True)
    registration_date = models.CharField(max_length=100, blank=True, null=True)
    issue_date = models.CharField(max_length=100, blank=True, null=True)
    printing_date = models.CharField(max_length=100, blank=True, null=True)
    # Business identity
    business_name = models.CharField(max_length=500, blank=True, null=True)
    category = models.CharField(max_length=200, blank=True, null=True)
    legal_form = models.CharField(max_length=200, blank=True, null=True)
    # Address
    registered_address = models.TextField(blank=True, null=True)
    # Contact
    phone = models.CharField(max_length=100, blank=True, null=True)
    email = models.CharField(max_length=200, blank=True, null=True)
    po_box = models.CharField(max_length=200, blank=True, null=True)
    # Responsible person
    responsible_person = models.JSONField(blank=True, null=True)
    # Parent company
    parent_company = models.JSONField(blank=True, null=True)
    # Activities
    business_activities = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "documents_resolved_rdb_candidate"
        managed = True
        indexes = [
            models.Index(
                fields=["document_id"],
                name="rrdc_doc_idx",
            ),
            models.Index(
                fields=["review_decision_id"],
                name="rrdc_decision_idx",
            ),
        ]

    def __str__(self) -> str:
        return f"ResolvedRDBCandidate for case {self.review_case_id}"


class VerificationCase(models.Model):
    """Official RDB verification case — separate from ReviewCase.

    Lifecycle: PENDING → SUBMITTED → PROCESSING → COMPLETED | FAILED
    The business outcome (VERIFIED / NOT_VERIFIED) is in the evidence,
    not in the case status.
    """

    class CaseStatus(models.TextChoices):
        PENDING = "pending", "Pending"
        SUBMITTED = "submitted", "Submitted"
        PROCESSING = "processing", "Processing"
        COMPLETED = "completed", "Completed"
        FAILED = "failed", "Failed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    document_id = models.UUIDField(db_index=True)
    review_case_id = models.UUIDField(
        db_index=True,
        help_text="UUID of the ReviewCase that produced the resolved candidate.",
    )
    validation_run_id = models.UUIDField(db_index=True)
    extraction_run_id = models.UUIDField(db_index=True)
    resolved_candidate_id = models.UUIDField(
        db_index=True,
        help_text="UUID of the ResolvedRDBCandidate submitted for verification.",
    )
    status = models.CharField(
        max_length=20,
        choices=CaseStatus.choices,
        default=CaseStatus.PENDING,
        db_index=True,
    )
    submitted_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "documents_verification_case"
        managed = True
        indexes = [
            models.Index(
                fields=["document_id", "status"],
                name="vcase_doc_status_idx",
            ),
            models.Index(
                fields=["review_case_id"],
                name="vcase_review_idx",
            ),
        ]

    def __str__(self) -> str:
        return f"VerificationCase ({self.status}) for doc {self.document_id}"


class VerificationEvidence(models.Model):
    """Immutable evidence from an official RDB verification attempt.

    Once created, this record must never be mutated.
    """

    class Outcome(models.TextChoices):
        VERIFIED = "verified", "Verified"
        NOT_VERIFIED = "not_verified", "Not Verified"
        UNAVAILABLE = "unavailable", "Unavailable"
        FAILED = "failed", "Failed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    verification_case_id = models.UUIDField(
        unique=True,
        db_index=True,
        help_text="UUID of the VerificationCase.",
    )
    provider = models.CharField(
        max_length=100,
        help_text="Name of the verification provider.",
    )
    provider_reference = models.CharField(max_length=200, blank=True, default="")
    request_reference = models.CharField(max_length=200, blank=True, default="")
    verification_timestamp = models.DateTimeField(null=True, blank=True)
    outcome = models.CharField(
        max_length=20,
        choices=Outcome.choices,
    )
    matched_registration_identifier = models.CharField(
        max_length=200, blank=True, null=True,
    )
    matched_legal_name = models.CharField(
        max_length=500, blank=True, null=True,
    )
    response_hash = models.CharField(
        max_length=64, blank=True, default="",
        help_text="SHA-256 of the provider response.",
    )
    response_snapshot_reference = models.CharField(
        max_length=500, blank=True, default="",
    )
    adapter_name = models.CharField(max_length=100, blank=True, default="")
    adapter_version = models.CharField(max_length=50, blank=True, default="")
    verification_policy_version = models.CharField(
        max_length=50, blank=True, default="",
    )
    error_code = models.CharField(max_length=100, blank=True, null=True)
    error_message = models.TextField(blank=True, null=True)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "documents_verification_evidence"
        managed = True
        indexes = [
            models.Index(
                fields=["verification_case_id"],
                name="vevid_case_idx",
            ),
            models.Index(
                fields=["outcome"],
                name="vevid_outcome_idx",
            ),
        ]

    def __str__(self) -> str:
        return f"VerificationEvidence ({self.outcome}) for case {self.verification_case_id}"


class Promotion(models.Model):
    """Business Profile Promotion from Verified Data.

    Immutable once terminal.  Preserves full provenance.
    """

    class PromotionStatus(models.TextChoices):
        PENDING = "pending", "Pending"
        APPLIED = "applied", "Applied"
        NO_CHANGE = "no_change", "No Change"
        REJECTED = "rejected", "Rejected"
        FAILED = "failed", "Failed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    business_id = models.UUIDField(
        db_index=True,
        help_text="UUID of the business/vendor being promoted to.",
    )
    document_id = models.UUIDField(db_index=True)
    verification_case_id = models.UUIDField(db_index=True)
    verification_evidence_id = models.UUIDField(
        db_index=True,
        help_text="UUID of the VerificationEvidence (must be VERIFIED).",
    )
    resolved_candidate_id = models.UUIDField(db_index=True)
    status = models.CharField(
        max_length=20,
        choices=PromotionStatus.choices,
        default=PromotionStatus.PENDING,
        db_index=True,
    )
    policy_version = models.CharField(max_length=50, blank=True, default="")
    promoted_by = models.UUIDField(null=True, blank=True)
    conflict_details = models.TextField(blank=True, null=True)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "documents_promotion"
        managed = True
        indexes = [
            models.Index(
                fields=["business_id", "status"],
                name="promo_biz_status_idx",
            ),
            models.Index(
                fields=["verification_evidence_id"],
                name="promo_evidence_idx",
            ),
            models.Index(
                fields=["document_id"],
                name="promo_doc_idx",
            ),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["business_id", "verification_evidence_id"],
                name="promo_biz_evidence_unique",
            ),
        ]

    def __str__(self) -> str:
        return f"Promotion ({self.status}) for business {self.business_id}"


class FieldPromotionRecord(models.Model):
    """Immutable record of a single field promotion."""

    class DataSource(models.TextChoices):
        USER_PROVIDED = "user_provided", "User Provided"
        SYSTEM_DERIVED = "system_derived", "System Derived"
        HUMAN_REVIEWED = "human_reviewed", "Human Reviewed"
        RDB_OFFICIAL = "rdb_official", "RDB Official"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    promotion_id = models.UUIDField(
        db_index=True,
        help_text="UUID of the Promotion.",
    )
    business_id = models.UUIDField(db_index=True)
    field_name = models.CharField(max_length=100)
    old_value = models.TextField(blank=True, null=True)
    new_value = models.TextField(blank=True, null=True)
    source = models.CharField(
        max_length=20,
        choices=DataSource.choices,
        default=DataSource.RDB_OFFICIAL,
    )
    verification_evidence_id = models.UUIDField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "documents_field_promotion_record"
        managed = True
        indexes = [
            models.Index(
                fields=["promotion_id"],
                name="fpr_promo_idx",
            ),
            models.Index(
                fields=["business_id", "field_name"],
                name="fpr_biz_field_idx",
            ),
        ]

    def __str__(self) -> str:
        return f"FieldPromotion ({self.field_name}) for promotion {self.promotion_id}"
