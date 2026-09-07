"""Tests for the Document aggregate, value objects, and domain errors."""

import uuid

import pytest

from domain.documents.document import Document
from domain.documents.document_status import (
    DocumentStatus,
    allowed_transitions,
    is_valid_transition,
)
from domain.documents.document_type import DocumentType
from domain.documents.errors import (
    DocumentAuthorizationError,
    DocumentValidationError,
    InvalidDocumentTransition,
)
from domain.documents.hash_value import SHA256Hash


# ── Fixtures ──────────────────────────────────────────────────────

def _make_doc(**overrides) -> Document:
    """Create a valid Document with sensible defaults."""
    defaults = dict(
        id=uuid.uuid4(),
        owner_id=uuid.uuid4(),
        document_type=DocumentType.BUSINESS_REGISTRATION,
        original_filename="reg_cert.pdf",
        mime_type="application/pdf",
        file_size=1024,
        storage_reference="vendor_verification_documents/abc-123",
        sha256=SHA256Hash("a" * 64),
    )
    defaults.update(overrides)
    return Document(**defaults)


# ── SHA256Hash tests ──────────────────────────────────────────────

class TestSHA256Hash:
    def test_valid_hash(self):
        h = SHA256Hash("a" * 64)
        assert h.value == "a" * 64
        assert str(h) == "a" * 64

    def test_uppercase_normalized(self):
        h = SHA256Hash("A" * 64)
        assert h.value == "a" * 64

    def test_whitespace_trimmed(self):
        h = SHA256Hash("  " + "b" * 64 + "  ")
        assert h.value == "b" * 64

    def test_too_short_rejected(self):
        with pytest.raises(ValueError, match="64 lowercase hex"):
            SHA256Hash("abc123")

    def test_too_long_rejected(self):
        with pytest.raises(ValueError, match="64 lowercase hex"):
            SHA256Hash("a" * 65)

    def test_non_hex_rejected(self):
        with pytest.raises(ValueError, match="64 lowercase hex"):
            SHA256Hash("g" * 64)

    def test_empty_rejected(self):
        with pytest.raises(ValueError, match="64 lowercase hex"):
            SHA256Hash("")

    def test_non_string_rejected(self):
        with pytest.raises(TypeError, match="must be a string"):
            SHA256Hash(12345)

    def test_equality(self):
        a = SHA256Hash("a" * 64)
        b = SHA256Hash("a" * 64)
        c = SHA256Hash("b" * 64)
        assert a == b
        assert a != c

    def test_hashable(self):
        h = SHA256Hash("a" * 64)
        assert hash(h) == hash("a" * 64)

    def test_repr(self):
        h = SHA256Hash("a" * 64)
        assert "aaaaaaaaaaaa" in repr(h)

    def test_immutable(self):
        h = SHA256Hash("a" * 64)
        with pytest.raises(AttributeError, match="immutable"):
            h._value = "b" * 64


# ── DocumentType tests ────────────────────────────────────────────

class TestDocumentType:
    def test_all_values(self):
        assert DocumentType.BUSINESS_REGISTRATION.value == "business_registration"
        assert DocumentType.TAX_CERTIFICATE.value == "tax_certificate"
        assert DocumentType.TRADE_LICENSE.value == "trade_license"
        assert DocumentType.OWNER_ID.value == "owner_id"
        assert DocumentType.OTHER.value == "other"

    def test_string_enum(self):
        assert isinstance(DocumentType.BUSINESS_REGISTRATION, str)
        assert DocumentType.BUSINESS_REGISTRATION == "business_registration"# ── DocumentStatus tests ──────────────────────────────────────────
class TestDocumentStatus:
    def test_all_values(self):
        assert DocumentStatus.UPLOADED.value == "uploaded"
        assert DocumentStatus.QUEUED.value == "queued"
        assert DocumentStatus.PROCESSING.value == "processing"
        assert DocumentStatus.EXTRACTED.value == "extracted"
        assert DocumentStatus.FAILED.value == "failed"# ── State machine tests ──────────────────────────────────────────
class TestStateMachine:
    def test_uploaded_to_queued(self):
        assert is_valid_transition(DocumentStatus.UPLOADED, DocumentStatus.QUEUED)

    def test_queued_to_processing(self):
        assert is_valid_transition(DocumentStatus.QUEUED, DocumentStatus.PROCESSING)

    def test_processing_to_failed(self):
        assert is_valid_transition(DocumentStatus.PROCESSING, DocumentStatus.FAILED)

    def test_processing_to_extracted(self):
        assert is_valid_transition(DocumentStatus.PROCESSING, DocumentStatus.EXTRACTED)

    def test_uploaded_to_processing_rejected(self):
        assert not is_valid_transition(DocumentStatus.UPLOADED, DocumentStatus.PROCESSING)

    def test_uploaded_to_failed_rejected(self):
        assert not is_valid_transition(DocumentStatus.UPLOADED, DocumentStatus.FAILED)

    def test_uploaded_to_extracted_rejected(self):
        assert not is_valid_transition(DocumentStatus.UPLOADED, DocumentStatus.EXTRACTED)

    def test_queued_to_failed_rejected(self):
        assert not is_valid_transition(DocumentStatus.QUEUED, DocumentStatus.FAILED)

    def test_queued_to_extracted_rejected(self):
        assert not is_valid_transition(DocumentStatus.QUEUED, DocumentStatus.EXTRACTED)

    def test_extracted_is_terminal(self):
        assert allowed_transitions(DocumentStatus.EXTRACTED) == set()

    def test_failed_is_terminal(self):
        assert allowed_transitions(DocumentStatus.FAILED) == set()

    def test_allowed_transitions_uploaded(self):
        assert allowed_transitions(DocumentStatus.UPLOADED) == {DocumentStatus.QUEUED}

    def test_allowed_transitions_queued(self):
        assert allowed_transitions(DocumentStatus.QUEUED) == {DocumentStatus.PROCESSING}

    def test_allowed_transitions_processing(self):
        assert allowed_transitions(DocumentStatus.PROCESSING) == {
            DocumentStatus.EXTRACTED, DocumentStatus.FAILED
        }


# ── Document entity tests ────────────────────────────────────────

class TestDocument:
    def test_create_valid(self):
        doc = _make_doc()
        assert doc.status == DocumentStatus.UPLOADED
        assert doc.failure_reason is None

    def test_queue(self):
        doc = _make_doc()
        doc.queue()
        assert doc.status == DocumentStatus.QUEUED

    def test_start_processing(self):
        doc = _make_doc()
        doc.queue()
        doc.start_processing()
        assert doc.status == DocumentStatus.PROCESSING

    def test_mark_failed(self):
        doc = _make_doc()
        doc.queue()
        doc.start_processing()
        doc.mark_failed("OCR service unavailable")
        assert doc.status == DocumentStatus.FAILED
        assert doc.failure_reason == "OCR service unavailable"

    def test_cannot_queue_from_processing(self):
        doc = _make_doc()
        doc.queue()
        doc.start_processing()
        with pytest.raises(InvalidDocumentTransition):
            doc.queue()

    def test_cannot_skip_to_processing(self):
        doc = _make_doc()
        with pytest.raises(InvalidDocumentTransition):
            doc.start_processing()

    def test_cannot_fail_from_uploaded(self):
        doc = _make_doc()
        with pytest.raises(InvalidDocumentTransition):
            doc.mark_failed("error")

    def test_cannot_recover_from_failed(self):
        doc = _make_doc()
        doc.queue()
        doc.start_processing()
        doc.mark_failed("error")
        with pytest.raises(InvalidDocumentTransition):
            doc.queue()

    def test_mark_failed_requires_reason(self):
        doc = _make_doc()
        doc.queue()
        doc.start_processing()
        with pytest.raises(DocumentValidationError, match="failure_reason"):
            doc.mark_failed("")

    def test_cannot_fail_from_queued(self):
        doc = _make_doc()
        doc.queue()
        with pytest.raises(InvalidDocumentTransition):
            doc.mark_failed("error")

    # ── EXTRACTED state tests ─────────────────────────────────────
    def test_mark_extracted(self):
        doc = _make_doc()
        doc.queue()
        doc.start_processing()
        doc.mark_extracted()
        assert doc.status == DocumentStatus.EXTRACTED
        assert doc.extracted_at is not None

    def test_cannot_extract_from_queued(self):
        doc = _make_doc()
        doc.queue()
        with pytest.raises(InvalidDocumentTransition):
            doc.mark_extracted()

    def test_cannot_extract_from_uploaded(self):
        doc = _make_doc()
        with pytest.raises(InvalidDocumentTransition):
            doc.mark_extracted()

    def test_cannot_extract_from_failed(self):
        doc = _make_doc()
        doc.queue()
        doc.start_processing()
        doc.mark_failed("error")
        with pytest.raises(InvalidDocumentTransition):
            doc.mark_extracted()

    def test_cannot_recover_from_extracted(self):
        doc = _make_doc()
        doc.queue()
        doc.start_processing()
        doc.mark_extracted()
        with pytest.raises(InvalidDocumentTransition):
            doc.queue()

    # ── Processing tracking tests ─────────────────────────────────
    def test_start_processing_sets_job_id(self):
        job_id = uuid.uuid4()
        doc = _make_doc()
        doc.queue()
        doc.start_processing(job_id=job_id)
        assert doc.processing_job_id == job_id
        assert doc.processing_started_at is not None

    def test_start_processing_without_job_id(self):
        doc = _make_doc()
        doc.queue()
        doc.start_processing()
        assert doc.processing_job_id is None
        assert doc.processing_started_at is not None

    def test_mark_extracted_sets_extracted_at(self):
        doc = _make_doc()
        doc.queue()
        doc.start_processing()
        doc.mark_extracted()
        assert doc.extracted_at is not None

    # ── Full lifecycle test ───────────────────────────────────────
    def test_full_successful_lifecycle(self):
        doc = _make_doc()
        job_id = uuid.uuid4()
        doc.queue()
        doc.start_processing(job_id=job_id)
        doc.mark_extracted()
        assert doc.status == DocumentStatus.EXTRACTED
        assert doc.processing_job_id == job_id
        assert doc.processing_started_at is not None
        assert doc.extracted_at is not None

    def test_full_failed_lifecycle(self):
        doc = _make_doc()
        doc.queue()
        doc.start_processing()
        doc.mark_failed("STORAGE_UNAVAILABLE")
        assert doc.status == DocumentStatus.FAILED
        assert doc.failure_reason == "STORAGE_UNAVAILABLE"

    def test_validation_empty_filename(self):
        with pytest.raises(DocumentValidationError, match="original_filename"):
            _make_doc(original_filename="")

    def test_validation_empty_mime_type(self):
        with pytest.raises(DocumentValidationError, match="mime_type"):
            _make_doc(mime_type="")

    def test_validation_zero_file_size(self):
        with pytest.raises(DocumentValidationError, match="file_size"):
            _make_doc(file_size=0)

    def test_validation_empty_storage_reference(self):
        with pytest.raises(DocumentValidationError, match="storage_reference"):
            _make_doc(storage_reference="")

    def test_validation_invalid_sha256_type(self):
        with pytest.raises(DocumentValidationError, match="sha256"):
            _make_doc(sha256="not-a-hash-object")

    def test_string_coercion(self):
        doc = _make_doc(
            document_type="tax_certificate",
            status="uploaded",
        )
        assert doc.document_type == DocumentType.TAX_CERTIFICATE
        assert doc.status == DocumentStatus.UPLOADED

    def test_immutable_fields_preserved_after_lifecycle(self):
        """Immutable fields must not change after lifecycle transitions."""
        doc = _make_doc()
        original_id = doc.id
        original_owner = doc.owner_id
        original_sha256 = doc.sha256
        original_filename = doc.original_filename
        original_type = doc.document_type
        original_created = doc.created_at

        doc.queue()
        doc.start_processing()
        doc.mark_extracted()

        assert doc.id == original_id
        assert doc.owner_id == original_owner
        assert doc.sha256 == original_sha256
        assert doc.original_filename == original_filename
        assert doc.document_type == original_type
        assert doc.created_at == original_created
