"""DRF serializers for the Document Verification Pipeline API.

These serializers handle HTTP input/output transformation ONLY.
They do NOT:
- query ORM models
- save ORM models
- invoke repositories
- call Celery
- call RDB/OCR
- calculate authorization
- mutate domain entities
- change statuses

The serializer's job is input/output transformation.
"""

from __future__ import annotations

from rest_framework import serializers


# ── Document serializers ────────────────────────────────────────────


class DocumentUploadSerializer(serializers.Serializer):
    """Validate the document upload request payload."""

    document_type = serializers.ChoiceField(
        choices=[
            "business_registration",
            "tax_certificate",
            "trade_license",
            "owner_id",
            "other",
        ],
        help_text="Type of verification document",
    )
    document = serializers.FileField(
        help_text="The document file (PDF only)",
    )

    class Meta:
        extra_kwargs = {"status": {"error_messages": {"invalid": "Field not accepted."}}}


class DocumentSerializer(serializers.Serializer):
    """Serialize a Document DTO for API responses."""

    id = serializers.UUIDField(read_only=True)
    owner_id = serializers.UUIDField(read_only=True)
    document_type = serializers.CharField(read_only=True)
    original_filename = serializers.CharField(read_only=True)
    mime_type = serializers.CharField(read_only=True)
    file_size = serializers.IntegerField(read_only=True)
    sha256 = serializers.CharField(read_only=True)
    status = serializers.CharField(read_only=True)
    failure_reason = serializers.CharField(read_only=True, allow_null=True)
    created_at = serializers.DateTimeField(read_only=True)
    updated_at = serializers.DateTimeField(read_only=True)


class DocumentStatusSerializer(serializers.Serializer):
    """Serialize document status for API responses.

    SECURITY: Does NOT include storage_reference, internal references.
    """

    id = serializers.UUIDField(read_only=True)
    document_type = serializers.CharField(read_only=True)
    status = serializers.CharField(read_only=True)
    failure_reason = serializers.CharField(read_only=True, allow_null=True)
    created_at = serializers.DateTimeField(read_only=True)
    updated_at = serializers.DateTimeField(read_only=True)


class DocumentProcessSerializer(serializers.Serializer):
    """Request body for document processing (empty — action endpoint)."""


class PipelineStatusSerializer(serializers.Serializer):
    """Serialize consolidated pipeline status."""

    document = serializers.DictField(read_only=True)
    ocr = serializers.DictField(read_only=True)
    extraction = serializers.DictField(read_only=True)
    validation = serializers.DictField(read_only=True)
    review = serializers.DictField(read_only=True)
    official_verification = serializers.DictField(read_only=True)
    promotion = serializers.DictField(read_only=True)
    business_status = serializers.DictField(read_only=True)


# ── OCR serializers ─────────────────────────────────────────────────


class OCRPageSerializer(serializers.Serializer):
    """Serialize a single OCR page."""

    page_number = serializers.IntegerField(read_only=True)
    text = serializers.CharField(read_only=True)
    confidence = serializers.FloatField(read_only=True, allow_null=True)
    regions = serializers.ListField(read_only=True, default=list)
    bounding_boxes = serializers.ListField(read_only=True, default=list)


class OCREvidenceSerializer(serializers.Serializer):
    """Serialize OCR evidence for API responses."""

    id = serializers.UUIDField(read_only=True)
    processing_run_id = serializers.UUIDField(read_only=True)
    document_id = serializers.UUIDField(read_only=True)
    engine = serializers.CharField(read_only=True)
    engine_version = serializers.CharField(read_only=True)
    language = serializers.CharField(read_only=True)
    raw_text = serializers.CharField(read_only=True)
    pages = serializers.ListField(read_only=True, default=list)
    metadata = serializers.DictField(read_only=True, default=dict)
    warnings = serializers.ListField(read_only=True, default=list)
    created_at = serializers.DateTimeField(read_only=True)


# ── Extraction serializers ──────────────────────────────────────────


class ExtractionRunSerializer(serializers.Serializer):
    """Serialize an extraction run."""

    id = serializers.UUIDField(read_only=True)
    document_id = serializers.UUIDField(read_only=True)
    processing_run_id = serializers.UUIDField(read_only=True)
    certificate_family = serializers.CharField(read_only=True, allow_null=True)
    classification_confidence = serializers.FloatField(
        read_only=True, allow_null=True
    )
    extractor_name = serializers.CharField(read_only=True, allow_null=True)
    extractor_version = serializers.CharField(read_only=True, allow_null=True)
    status = serializers.CharField(read_only=True)
    error_code = serializers.CharField(read_only=True, allow_null=True)
    error_message = serializers.CharField(read_only=True, allow_null=True)
    created_at = serializers.DateTimeField(read_only=True)
    updated_at = serializers.DateTimeField(read_only=True)


class CandidateSerializer(serializers.Serializer):
    """Serialize an extracted RDB candidate for API responses."""

    id = serializers.UUIDField(read_only=True)
    extraction_run_id = serializers.UUIDField(read_only=True)
    document_id = serializers.UUIDField(read_only=True)
    processing_run_id = serializers.UUIDField(read_only=True)
    certificate_family = serializers.CharField(read_only=True, allow_null=True)
    classification_confidence = serializers.FloatField(
        read_only=True, allow_null=True
    )
    legal_name = serializers.CharField(read_only=True, allow_null=True)
    business_name = serializers.CharField(read_only=True, allow_null=True)
    registration_identifier = serializers.CharField(
        read_only=True, allow_null=True
    )
    registration_date = serializers.CharField(read_only=True, allow_null=True)
    issue_date = serializers.CharField(read_only=True, allow_null=True)
    printing_date = serializers.CharField(read_only=True, allow_null=True)
    category = serializers.CharField(read_only=True, allow_null=True)
    legal_form = serializers.CharField(read_only=True, allow_null=True)
    registered_address = serializers.CharField(read_only=True, allow_null=True)
    phone = serializers.CharField(read_only=True, allow_null=True)
    email = serializers.CharField(read_only=True, allow_null=True)
    po_box = serializers.CharField(read_only=True, allow_null=True)
    responsible_person = serializers.JSONField(read_only=True, allow_null=True)
    parent_company = serializers.JSONField(read_only=True, allow_null=True)
    business_activities = serializers.JSONField(read_only=True, default=list)
    warnings = serializers.JSONField(read_only=True, default=list)
    created_at = serializers.DateTimeField(read_only=True)


# ── Validation serializers ──────────────────────────────────────────


class ValidationFindingSerializer(serializers.Serializer):
    """Serialize a single validation finding."""

    id = serializers.UUIDField(read_only=True)
    validation_run_id = serializers.UUIDField(read_only=True)
    document_id = serializers.UUIDField(read_only=True)
    extraction_run_id = serializers.UUIDField(read_only=True)
    field = serializers.CharField(read_only=True)
    code = serializers.CharField(read_only=True)
    severity = serializers.CharField(read_only=True)
    message = serializers.CharField(read_only=True)
    actual_value = serializers.CharField(read_only=True, allow_null=True)
    requires_review = serializers.BooleanField(read_only=True)
    created_at = serializers.DateTimeField(read_only=True)


class ValidationFieldResultSerializer(serializers.Serializer):
    """Serialize a single field validation result."""

    id = serializers.UUIDField(read_only=True)
    validation_run_id = serializers.UUIDField(read_only=True)
    field = serializers.CharField(read_only=True)
    status = serializers.CharField(read_only=True)
    candidate_value = serializers.CharField(read_only=True, allow_null=True)
    confidence = serializers.FloatField(read_only=True, allow_null=True)
    created_at = serializers.DateTimeField(read_only=True)


class ValidationRunSerializer(serializers.Serializer):
    """Serialize a validation run."""

    id = serializers.UUIDField(read_only=True)
    document_id = serializers.UUIDField(read_only=True)
    extraction_run_id = serializers.UUIDField(read_only=True)
    status = serializers.CharField(read_only=True)
    validator_name = serializers.CharField(read_only=True, allow_null=True)
    validator_version = serializers.CharField(read_only=True, allow_null=True)
    overall_result = serializers.CharField(read_only=True, allow_null=True)
    error_code = serializers.CharField(read_only=True, allow_null=True)
    error_message = serializers.CharField(read_only=True, allow_null=True)
    started_at = serializers.DateTimeField(read_only=True, allow_null=True)
    completed_at = serializers.DateTimeField(read_only=True, allow_null=True)
    created_at = serializers.DateTimeField(read_only=True)
    updated_at = serializers.DateTimeField(read_only=True)


class ValidationSerializer(serializers.Serializer):
    """Serialize complete validation data for a document."""

    run = ValidationRunSerializer(read_only=True, allow_null=True)
    findings = ValidationFindingSerializer(read_only=True, many=True)
    field_results = ValidationFieldResultSerializer(read_only=True, many=True)


class ValidationHistorySerializer(serializers.Serializer):
    """Serialize validation history for a document."""

    runs = ValidationRunSerializer(read_only=True, many=True)


# ── Review serializers ──────────────────────────────────────────────


class ReviewCorrectionInputSerializer(serializers.Serializer):
    """Input serializer for a single correction."""

    field_name = serializers.CharField(
        max_length=100,
        help_text="Canonical field name to correct",
    )
    corrected_value = serializers.CharField(
        allow_null=True,
        help_text="Corrected value",
    )
    reason = serializers.CharField(
        required=False,
        default="",
        help_text="Why the correction was made",
    )


class ReviewCorrectionsInputSerializer(serializers.Serializer):
    """Input serializer for correct-and-approve endpoint."""

    corrections = ReviewCorrectionInputSerializer(many=True)
    reason = serializers.CharField(required=False, default="")
    notes = serializers.CharField(required=False, default="")


class ReviewDecisionSerializer(serializers.Serializer):
    """Serialize a review decision."""

    id = serializers.UUIDField(read_only=True)
    review_case_id = serializers.UUIDField(read_only=True)
    reviewer_id = serializers.UUIDField(read_only=True)
    decision_type = serializers.CharField(read_only=True)
    reason = serializers.CharField(read_only=True)
    notes = serializers.CharField(read_only=True)
    created_at = serializers.DateTimeField(read_only=True)


class ReviewCaseSerializer(serializers.Serializer):
    """Serialize a review case."""

    id = serializers.UUIDField(read_only=True)
    document_id = serializers.UUIDField(read_only=True)
    validation_run_id = serializers.UUIDField(read_only=True)
    extraction_run_id = serializers.UUIDField(read_only=True)
    status = serializers.CharField(read_only=True)
    assigned_reviewer_id = serializers.UUIDField(read_only=True, allow_null=True)
    assigned_at = serializers.DateTimeField(read_only=True, allow_null=True)
    decision_type = serializers.CharField(read_only=True, allow_null=True)
    decision_reason = serializers.CharField(read_only=True, allow_null=True)
    created_at = serializers.DateTimeField(read_only=True)
    updated_at = serializers.DateTimeField(read_only=True)


class ReviewEvidenceSerializer(serializers.Serializer):
    """Serialize complete review evidence."""

    document = serializers.DictField(read_only=True)
    ocr_evidence = serializers.DictField(read_only=True)
    candidate = serializers.DictField(read_only=True)
    validation = serializers.DictField(read_only=True)
    review_state = serializers.DictField(read_only=True)


class ReviewAssignSerializer(serializers.Serializer):
    """Input for assigning a reviewer."""

    reviewer_id = serializers.UUIDField()


class ReviewDecisionInputSerializer(serializers.Serializer):
    """Input for approve/reject endpoints."""

    reason = serializers.CharField(required=False, default="")
    notes = serializers.CharField(required=False, default="")

    def validate(self, attrs):
        """Reject status/outcome injection."""
        allowed = {"reason", "notes"}
        extra = set(self.initial_data.keys()) - allowed
        if extra:
            raise serializers.ValidationError(
                f"Unexpected fields: {', '.join(sorted(extra))}"
            )
        return attrs


# ── Official Verification serializers ───────────────────────────────


class VerificationCaseSerializer(serializers.Serializer):
    """Serialize a verification case."""

    id = serializers.UUIDField(read_only=True)
    document_id = serializers.UUIDField(read_only=True)
    review_case_id = serializers.UUIDField(read_only=True)
    status = serializers.CharField(read_only=True)
    business_outcome = serializers.CharField(read_only=True, allow_null=True)
    is_verified = serializers.BooleanField(read_only=True)
    submitted_at = serializers.DateTimeField(read_only=True, allow_null=True)
    completed_at = serializers.DateTimeField(read_only=True, allow_null=True)
    created_at = serializers.DateTimeField(read_only=True)


class VerificationEvidenceSerializer(serializers.Serializer):
    """Serialize verification evidence."""

    id = serializers.UUIDField(read_only=True)
    verification_case_id = serializers.UUIDField(read_only=True)
    provider = serializers.CharField(read_only=True)
    provider_reference = serializers.CharField(read_only=True)
    outcome = serializers.CharField(read_only=True)
    matched_registration_identifier = serializers.CharField(
        read_only=True, allow_null=True
    )
    matched_legal_name = serializers.CharField(read_only=True, allow_null=True)
    adapter_version = serializers.CharField(read_only=True)
    verification_timestamp = serializers.DateTimeField(
        read_only=True, allow_null=True
    )
    created_at = serializers.DateTimeField(read_only=True)


class OfficialVerificationRequestSerializer(serializers.Serializer):
    """Input for requesting official verification."""

    review_case_id = serializers.UUIDField()
    resolved_candidate_id = serializers.UUIDField()

    def validate(self, attrs):
        """Reject unknown fields that clients might inject."""
        allowed = {"review_case_id", "resolved_candidate_id"}
        extra = set(self.initial_data.keys()) - allowed
        if extra:
            raise serializers.ValidationError(
                f"Unexpected fields: {', '.join(sorted(extra))}"
            )
        return attrs


class OfficialVerificationRetrySerializer(serializers.Serializer):
    """Input for retrying verification (empty — action endpoint)."""


# ── Promotion serializers ───────────────────────────────────────────


class PromotionSerializer(serializers.Serializer):
    """Serialize a promotion record."""

    id = serializers.UUIDField(read_only=True)
    business_id = serializers.UUIDField(read_only=True)
    document_id = serializers.UUIDField(read_only=True)
    status = serializers.CharField(read_only=True)
    fields_promoted = serializers.ListField(read_only=True)
    conflict_details = serializers.CharField(read_only=True, allow_null=True)
    promoted_at = serializers.DateTimeField(read_only=True)
    policy_version = serializers.CharField(read_only=True)


class PromotionRequestSerializer(serializers.Serializer):
    """Input for requesting promotion."""

    document_id = serializers.UUIDField()
    verification_evidence_id = serializers.UUIDField()

    def validate(self, attrs):
        """Reject authority-injecting fields."""
        allowed = {"document_id", "verification_evidence_id"}
        extra = set(self.initial_data.keys()) - allowed
        if extra:
            raise serializers.ValidationError(
                f"Unexpected fields: {', '.join(sorted(extra))}"
            )
        return attrs


class ProvenanceSerializer(serializers.Serializer):
    """Serialize verification provenance for a business."""

    registration_identifier = serializers.CharField(
        read_only=True, allow_null=True
    )
    legal_name = serializers.CharField(read_only=True, allow_null=True)
    legal_form = serializers.CharField(read_only=True, allow_null=True)
    registered_address = serializers.CharField(read_only=True, allow_null=True)
    registration_identity_verified = serializers.BooleanField(read_only=True)
    verified_at = serializers.DateTimeField(read_only=True, allow_null=True)
    verification_evidence_id = serializers.CharField(
        read_only=True, allow_null=True
    )
    verification_case_id = serializers.CharField(
        read_only=True, allow_null=True
    )
    document_id = serializers.CharField(read_only=True, allow_null=True)
    source = serializers.CharField(read_only=True, allow_null=True)


# ── Business Status serializers ─────────────────────────────────────


class StatusVerificationCaseSerializer(serializers.Serializer):
    """Serialize a status verification case."""

    id = serializers.UUIDField(read_only=True)
    business_id = serializers.UUIDField(read_only=True)
    status = serializers.CharField(read_only=True)
    verification_outcome = serializers.CharField(
        read_only=True, allow_null=True
    )
    authoritative_status = serializers.CharField(
        read_only=True, allow_null=True
    )
    is_fresh = serializers.BooleanField(read_only=True)
    checked_at = serializers.DateTimeField(read_only=True, allow_null=True)
    created_at = serializers.DateTimeField(read_only=True)


class BusinessCurrentStatusSerializer(serializers.Serializer):
    """Serialize current business status."""

    business_id = serializers.UUIDField(read_only=True)
    current_status = serializers.CharField(read_only=True)
    verification_outcome = serializers.CharField(
        read_only=True, allow_null=True
    )
    last_verified_at = serializers.DateTimeField(
        read_only=True, allow_null=True
    )
    is_fresh = serializers.BooleanField(read_only=True)
    provider = serializers.CharField(read_only=True, allow_null=True)
    registration_identifier = serializers.CharField(
        read_only=True, allow_null=True
    )


class StatusHistoryEntrySerializer(serializers.Serializer):
    """Serialize a single status history entry."""

    id = serializers.UUIDField(read_only=True)
    checked_at = serializers.DateTimeField(read_only=True, allow_null=True)
    outcome = serializers.CharField(read_only=True)
    authoritative_status = serializers.CharField(
        read_only=True, allow_null=True
    )
    provider = serializers.CharField(read_only=True)
    registration_identifier = serializers.CharField(
        read_only=True, allow_null=True
    )


class StatusHistorySerializer(serializers.Serializer):
    """Serialize status history."""

    entries = StatusHistoryEntrySerializer(read_only=True, many=True)


# ── Pagination ──────────────────────────────────────────────────────


class PaginationSerializer(serializers.Serializer):
    """Standard pagination wrapper."""

    count = serializers.IntegerField(read_only=True)
    next = serializers.URLField(read_only=True, allow_null=True)
    previous = serializers.URLField(read_only=True, allow_null=True)
    results = serializers.ListField(read_only=True)


# ── Error serializers ───────────────────────────────────────────────


class APIErrorSerializer(serializers.Serializer):
    """Standard API error response."""

    error = serializers.DictField(
        child=serializers.CharField(),
        help_text="Error details with code and message",
    )
