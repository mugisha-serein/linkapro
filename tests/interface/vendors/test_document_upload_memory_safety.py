"""Memory-safety and preflight contract for the verification-document view.

The validator must reject oversized uploads before any parsing happens, and
must only accept files that parse as real, unencrypted, non-empty PDFs.
"""

from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import resolve, reverse

from interface.vendors.views.profile import VendorVerificationDocumentView

from .test_verification_document_uploads import (
    encrypted_pdf_bytes,
    real_compressed_pdf_bytes,
    truncated_pdf_bytes,
    zero_page_pdf_bytes,
)


class OversizedUpload:
    """Upload stub whose read() explodes: proves oversize is rejected first."""

    def __init__(self, size, *, name="document.pdf", content_type="application/pdf"):
        self._size = size
        self.name = name
        self.content_type = content_type
        self.size = size
        self.position = 0
        self.read_called = False
        self.seek_calls = []

    def read(self, *args, **kwargs):
        self.read_called = True
        raise AssertionError("oversized upload must be rejected before any read")

    def tell(self):
        return self.position

    def seek(self, position):
        self.position = position
        self.seek_calls.append(position)


def test_verification_document_route_uses_streaming_view():
    resolved = resolve(reverse("vendor-verification-documents"))

    assert resolved.func.cls is VendorVerificationDocumentView


def test_pdf_validation_rejects_oversized_upload_before_parsing():
    max_size = 5 * 1024 * 1024
    upload = OversizedUpload(max_size + 1)

    error = VendorVerificationDocumentView()._validate_pdf(upload)

    assert error == {
        "document": ["Verification document is too large. Maximum size is 5MB."]
    }
    assert upload.read_called is False


def test_pdf_validation_accepts_real_compressed_pdf():
    upload = SimpleUploadedFile(
        "license.pdf", real_compressed_pdf_bytes(), content_type="application/pdf"
    )

    error = VendorVerificationDocumentView()._validate_pdf(upload)

    assert error is None


def test_pdf_validation_detects_encrypted_pdf():
    upload = SimpleUploadedFile(
        "license.pdf", encrypted_pdf_bytes(), content_type="application/pdf"
    )

    error = VendorVerificationDocumentView()._validate_pdf(upload)

    assert error == {"document": ["Password-protected PDFs cannot be processed."]}


def test_pdf_validation_detects_corrupt_pdf():
    upload = SimpleUploadedFile(
        "license.pdf", truncated_pdf_bytes(), content_type="application/pdf"
    )

    error = VendorVerificationDocumentView()._validate_pdf(upload)

    assert error == {
        "document": ["Verification document appears to be incomplete or corrupt."]
    }


def test_pdf_validation_detects_zero_page_pdf():
    upload = SimpleUploadedFile(
        "license.pdf", zero_page_pdf_bytes(), content_type="application/pdf"
    )

    error = VendorVerificationDocumentView()._validate_pdf(upload)

    assert error == {
        "document": ["Verification document must contain at least one page."]
    }


def test_pdf_validation_rejects_non_pdf_header():
    upload = SimpleUploadedFile(
        "license.pdf", b"PK\x03\x04 not a pdf", content_type="application/pdf"
    )

    error = VendorVerificationDocumentView()._validate_pdf(upload)

    assert error == {
        "document": ["Verification document is not a valid PDF file."]
    }
