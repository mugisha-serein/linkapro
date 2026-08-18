"""Regression tests for vendor verification document uploads.

Covers two production bugs that made ``POST /api/django/vendors/profile/
verification-documents/`` fail for every real upload:

1. The old validator scanned raw bytes for the literal marker ``/Type /Page``,
   which modern (compressed) PDFs never contain — so every real PDF produced a
   400 "must contain at least one page".  Validation now parses the PDF with
   pypdf (see ``VendorVerificationDocumentView._validate_pdf``).

2. Strict domain rehydration crashed with a 500 for stored draft/rejected
   profiles whose lifecycle metadata was inconsistent (e.g. a draft that still
   carried ``submitted_at``).  The model's ``save()`` now keeps persisted rows
   consistent with the domain invariants.
"""

import pytest
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from pypdf import PdfWriter
from rest_framework.test import APIClient
from weasyprint import HTML

from infrastructure.adapters.cloudinary_adapter import CloudinaryAdapter
from interface.vendors.models import VendorProfile as DjangoProfile
from interface.vendors.models import VerificationDocument

User = get_user_model()

CLOUDINARY_RESULT = {
    "secure_url": "https://res.cloudinary.com/example/raw/upload/v1/doc.pdf",
    "public_id": "vendor_verification_documents/abc-123",
}


def real_compressed_pdf_bytes() -> bytes:
    """A real, compressed PDF (browser-print / WeasyPrint class).

    The page objects live inside compressed object streams, so the raw file
    does NOT contain the literal ``/Type /Page`` bytes the old validator
    scanned for.  This is the exact class of file that used to be rejected.
    """
    output = __import__("io").BytesIO()
    HTML(
        string="<html><body><h1>Registration certificate</h1></body></html>"
    ).write_pdf(output)
    payload = output.getvalue()
    assert b"/Type /Page" not in payload and b"/Type/Page" not in payload, (
        "fixture must exercise the compressed-PDF path (no literal /Type /Page bytes)"
    )
    return payload


def blank_pdf_bytes(pages: int = 1) -> bytes:
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=200, height=200)
    output = __import__("io").BytesIO()
    writer.write(output)
    return output.getvalue()


def encrypted_pdf_bytes() -> bytes:
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    writer.encrypt(user_password="secret")
    output = __import__("io").BytesIO()
    writer.write(output)
    return output.getvalue()


def zero_page_pdf_bytes() -> bytes:
    writer = PdfWriter()
    output = __import__("io").BytesIO()
    writer.write(output)
    return output.getvalue()


def truncated_pdf_bytes() -> bytes:
    payload = blank_pdf_bytes()
    return payload[: len(payload) // 2]


def make_vendor_user(client: APIClient):
    user = User.objects.create_user(
        email="vendor@example.com",
        password="pass123",
        first_name="Vendor",
        last_name="User",
        role="vendor",
    )
    client.force_authenticate(user=user)
    return user


def make_profile(user, **kwargs):
    defaults = {
        "business_name": "Test Studio",
        "category": "photography",
        "description": "A complete vendor description for review.",
        "service_area": "Kigali",
        "contact_email": "test@example.com",
        "contact_phone": "+250700000000",
        "status": "pending_review",
    }
    defaults.update(kwargs)
    return DjangoProfile.objects.create(user=user, **defaults)


@pytest.fixture
def client():
    return APIClient()


@pytest.fixture
def stub_cloudinary_and_tasks(monkeypatch):
    monkeypatch.setattr(
        CloudinaryAdapter,
        "upload_file",
        lambda self, *args, **kwargs: CLOUDINARY_RESULT,
    )
    monkeypatch.setattr(
        "tasks.document_tasks.process_vendor_verification_document_task.delay",
        lambda document_id: None,
    )


def upload(
    client,
    payload: bytes,
    filename="doc.pdf",
    document_type="business_registration",
    content_type="application/pdf",
):
    document = SimpleUploadedFile(filename, payload, content_type=content_type)
    return client.post(
        reverse("vendor-verification-documents"),
        {"document_type": document_type, "document": document},
        format="multipart",
    )


# ---------------------------------------------------------------------------
# Bug A: real PDFs must be accepted
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_real_compressed_pdf_is_accepted(client, stub_cloudinary_and_tasks):
    """The exact regression: a browser-print-style compressed PDF used to 400."""
    make_profile(make_vendor_user(client))

    response = upload(client, real_compressed_pdf_bytes())

    assert response.status_code == 202, response.data
    document = VerificationDocument.objects.get()
    assert document.upload_status == VerificationDocument.UploadStatus.QUEUED


@pytest.mark.django_db
def test_pypdf_generated_pdf_is_accepted(client, stub_cloudinary_and_tasks):
    make_profile(make_vendor_user(client))

    response = upload(client, blank_pdf_bytes())

    assert response.status_code == 202, response.data


# ---------------------------------------------------------------------------
# Bug A: invalid files must still be rejected with the contract messages
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_garbage_bytes_rejected_as_not_a_valid_pdf(client):
    make_profile(make_vendor_user(client))

    response = upload(client, b"definitely not a pdf file")

    assert response.status_code == 400
    assert response.data["field_errors"]["document"][0] == (
        "Verification document is not a valid PDF file."
    )


@pytest.mark.django_db
def test_truncated_pdf_rejected_as_corrupt(client):
    make_profile(make_vendor_user(client))

    response = upload(client, truncated_pdf_bytes())

    assert response.status_code == 400
    assert response.data["field_errors"]["document"][0] == (
        "Verification document appears to be incomplete or corrupt."
    )


@pytest.mark.django_db
def test_encrypted_pdf_rejected_as_password_protected(client):
    make_profile(make_vendor_user(client))

    response = upload(client, encrypted_pdf_bytes())

    assert response.status_code == 400
    assert response.data["field_errors"]["document"][0] == (
        "Password-protected PDFs cannot be processed."
    )


@pytest.mark.django_db
def test_zero_page_pdf_rejected(client):
    make_profile(make_vendor_user(client))

    response = upload(client, zero_page_pdf_bytes())

    assert response.status_code == 400
    assert response.data["field_errors"]["document"][0] == (
        "Verification document must contain at least one page."
    )


@pytest.mark.django_db
def test_wrong_content_type_rejected(client):
    make_profile(make_vendor_user(client))

    response = upload(
        client, blank_pdf_bytes(), content_type="application/octet-stream"
    )

    assert response.status_code == 400
    assert (
        "must be uploaded as PDF files" in response.data["field_errors"]["document"][0]
    )


# ---------------------------------------------------------------------------
# Bug B: stored profile states that used to crash rehydration (500)
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_draft_profile_with_leftover_submission_metadata_does_not_crash(
    client, stub_cloudinary_and_tasks
):
    """A profile that was pending and returned to draft keeps leftover
    submitted_at on the row; rehydration must not 500 (and the row's metadata
    is normalized by the model's save())."""
    user = make_vendor_user(client)
    profile = make_profile(user)  # pending_review -> submitted_at auto-filled
    profile.status = DjangoProfile.Status.DRAFT
    profile.save(update_fields=["status", "updated_at"])

    response = upload(client, real_compressed_pdf_bytes())

    assert response.status_code == 202, response.data
    profile.refresh_from_db()
    assert profile.submitted_at is None


@pytest.mark.django_db
def test_rejected_profile_created_directly_does_not_crash(
    client, stub_cloudinary_and_tasks
):
    """A rejected profile created directly (no prior pending state, no
    submitted_at) used to 500 on rehydration; it must upload fine."""
    user = make_vendor_user(client)
    make_profile(
        user,
        status="rejected",
        rejection_reason="Please update your profile.",
    )

    response = upload(client, real_compressed_pdf_bytes())

    assert response.status_code == 202, response.data
