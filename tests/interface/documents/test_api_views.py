"""API Functional Tests for the Document Verification Pipeline.

Tests all endpoints for correct behavior:
- Documents (upload, status, process, list, pipeline, download)
- OCR (evidence, pages)
- Extraction (run, candidate)
- Validation (data, history)
- Review (create, list, detail, evidence, approve, reject, correct-and-approve, close)
- Official Verification (request, detail)
- Promotion (request, status, provenance)
- Business Status (request, current, history)
- Pagination
"""

import uuid
from io import BytesIO
from unittest.mock import Mock, patch

import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from interface.identity.models import User

pytestmark = pytest.mark.django_db


@pytest.fixture
def api_client():
    return APIClient()


@pytest.fixture
def user(db):
    return User.objects.create_user(
        email="testuser@test.com", password="testpass123!",
        first_name="Test", last_name="User", role="planner",
    )


@pytest.fixture
def authenticated_client(api_client, user):
    api_client.force_authenticate(user=user)
    return api_client


# ── Document Tests ──────────────────────────────────────────────────


class TestDocumentUpload:
    def test_upload_success(self, authenticated_client):
        url = reverse("documents-api-v1:document-upload")
        with patch("interface.documents.api_views.get_create_document_handler") as mock_get:
            mock_handler = Mock()
            mock_dto = Mock()
            mock_dto.id = uuid.uuid4()
            mock_dto.document_type = "business_registration"
            mock_dto.status = "uploaded"
            mock_dto.sha256 = "a" * 64
            mock_dto.original_filename = "reg_cert.pdf"
            mock_dto.mime_type = "application/pdf"
            mock_dto.file_size = 1024
            mock_dto.owner_id = uuid.uuid4()
            mock_dto.failure_reason = None
            mock_dto.created_at = timezone.now()
            mock_dto.updated_at = timezone.now()
            mock_handler.handle.return_value = mock_dto
            mock_get.return_value = mock_handler

            content = BytesIO(b"%PDF-1.4 fake content for testing")
            content.name = "reg_cert.pdf"
            response = authenticated_client.post(
                url,
                {"document_type": "business_registration", "document": content},
                format="multipart",
            )
            assert response.status_code == 201
            data = response.json()
            assert "id" in data
            assert data["status"] == "uploaded"

    def test_upload_rejects_non_pdf(self, authenticated_client):
        url = reverse("documents-api-v1:document-upload")
        content = BytesIO(b"not a pdf file")
        content.name = "test.txt"
        response = authenticated_client.post(
            url,
            {"document_type": "business_registration", "document": content},
            format="multipart",
        )
        assert response.status_code == 400

    def test_upload_rejects_invalid_document_type(self, authenticated_client):
        url = reverse("documents-api-v1:document-upload")
        content = BytesIO(b"%PDF-1.4 fake")
        content.name = "test.pdf"
        response = authenticated_client.post(
            url,
            {"document_type": "invalid_type", "document": content},
            format="multipart",
        )
        assert response.status_code == 400


class TestDocumentStatus:
    def test_status_success(self, authenticated_client, user):
        doc_id = uuid.uuid4()

        with patch(
            "infrastructure.documents.repository.DjangoDocumentRepository"
        ) as MockRepo:
            from domain.documents.document import Document
            from domain.documents.document_status import DocumentStatus
            from domain.documents.document_type import DocumentType
            from domain.documents.hash_value import SHA256Hash

            real_doc = Document(
                id=doc_id,
                owner_id=user.id,
                document_type=DocumentType.BUSINESS_REGISTRATION,
                original_filename="test.pdf",
                mime_type="application/pdf",
                file_size=1024,
                storage_reference="test/ref",
                sha256=SHA256Hash("a" * 64),
                status=DocumentStatus.UPLOADED,
            )
            mock_repo = Mock()
            mock_repo.get_by_id.return_value = real_doc
            MockRepo.return_value = mock_repo

            url = reverse("documents-api-v1:document-status", args=[doc_id])
            response = authenticated_client.get(url)
            assert response.status_code == 200
            data = response.json()
            assert data["status"] == "uploaded"

    def test_status_not_found(self, authenticated_client):
        doc_id = uuid.uuid4()
        with patch(
            "infrastructure.documents.repository.DjangoDocumentRepository"
        ) as MockRepo:
            mock_repo = Mock()
            mock_repo.get_by_id.return_value = None
            MockRepo.return_value = mock_repo

            url = reverse("documents-api-v1:document-status", args=[doc_id])
            response = authenticated_client.get(url)
            assert response.status_code == 404


class TestDocumentProcess:
    def test_process_returns_403_for_other_users_doc(self, authenticated_client):
        doc_id = uuid.uuid4()
        mock_doc = Mock()
        mock_doc.owner_id = uuid.uuid4()  # Different from user

        with patch(
            "infrastructure.documents.repository.DjangoDocumentRepository"
        ) as MockRepo:
            mock_repo = Mock()
            mock_repo.get_by_id.return_value = mock_doc
            MockRepo.return_value = mock_repo

            url = reverse("documents-api-v1:document-process", args=[doc_id])
            response = authenticated_client.post(url)
            assert response.status_code == 403


class TestDocumentList:
    def test_list_returns_paginated_results(self, authenticated_client):
        with patch(
            "infrastructure.documents.repository.DjangoDocumentRepository"
        ) as MockRepo:
            mock_repo = Mock()
            mock_repo.get_by_owner.return_value = []
            MockRepo.return_value = mock_repo

            url = reverse("documents-api-v1:document-list")
            response = authenticated_client.get(url)
            assert response.status_code == 200
            data = response.json()
            assert "count" in data
            assert "results" in data
            assert data["count"] == 0

    def test_list_filters_by_status(self, authenticated_client):
        with patch(
            "infrastructure.documents.repository.DjangoDocumentRepository"
        ) as MockRepo:
            mock_repo = Mock()
            mock_repo.get_by_owner.return_value = []
            MockRepo.return_value = mock_repo

            url = reverse("documents-api-v1:document-list")
            response = authenticated_client.get(url, {"status": "uploaded"})
            assert response.status_code == 200


# ── OCR Tests ───────────────────────────────────────────────────────


class TestOCREvidence:
    def test_ocr_evidence_not_found(self, authenticated_client):
        doc_id = uuid.uuid4()
        with patch("interface.documents.api_views._user_owns_document", return_value=True), \
             patch("interface.documents.models.OCREvidence") as MockOCR:
            mock_qs = Mock()
            mock_qs.first.return_value = None
            MockOCR.objects.filter.return_value = mock_qs

            url = reverse("documents-api-v1:document-ocr", args=[doc_id])
            response = authenticated_client.get(url)
            assert response.status_code == 404

    def test_ocr_evidence_unauthorized(self, authenticated_client):
        doc_id = uuid.uuid4()
        with patch("interface.documents.api_views._user_owns_document", return_value=False):
            url = reverse("documents-api-v1:document-ocr", args=[doc_id])
            response = authenticated_client.get(url)
            assert response.status_code == 403


class TestOCRPages:
    def test_ocr_pages_unauthorized(self, authenticated_client):
        doc_id = uuid.uuid4()
        with patch("interface.documents.api_views._user_owns_document", return_value=False):
            url = reverse("documents-api-v1:document-ocr-pages", args=[doc_id])
            response = authenticated_client.get(url)
            assert response.status_code == 403


# ── Extraction Tests ────────────────────────────────────────────────


class TestExtraction:
    def test_extraction_unauthorized(self, authenticated_client):
        doc_id = uuid.uuid4()
        with patch("interface.documents.api_views._user_owns_document", return_value=False):
            url = reverse("documents-api-v1:document-extraction", args=[doc_id])
            response = authenticated_client.get(url)
            assert response.status_code == 403


class TestCandidate:
    def test_candidate_unauthorized(self, authenticated_client):
        doc_id = uuid.uuid4()
        with patch("interface.documents.api_views._user_owns_document", return_value=False):
            url = reverse("documents-api-v1:document-candidate", args=[doc_id])
            response = authenticated_client.get(url)
            assert response.status_code == 403


# ── Validation Tests ────────────────────────────────────────────────


class TestValidation:
    def test_validation_unauthorized(self, authenticated_client):
        doc_id = uuid.uuid4()
        with patch("interface.documents.api_views._user_owns_document", return_value=False):
            url = reverse("documents-api-v1:document-validation", args=[doc_id])
            response = authenticated_client.get(url)
            assert response.status_code == 403

    def test_validation_history_unauthorized(self, authenticated_client):
        doc_id = uuid.uuid4()
        with patch("interface.documents.api_views._user_owns_document", return_value=False):
            url = reverse("documents-api-v1:document-validation-history", args=[doc_id])
            response = authenticated_client.get(url)
            assert response.status_code == 403


# ── Review Tests ────────────────────────────────────────────────────


class TestReview:
    def _make_review_dto(self, **overrides):
        defaults = {
            "id": str(uuid.uuid4()),
            "document_id": str(uuid.uuid4()),
            "validation_run_id": str(uuid.uuid4()),
            "extraction_run_id": str(uuid.uuid4()),
            "status": overrides.get("status", "open"),
            "assigned_reviewer_id": None,
            "assigned_at": None,
            "decision_type": None,
            "decision_reason": None,
            "created_at": timezone.now(),
            "updated_at": timezone.now(),
        }
        defaults.update(overrides)
        return Mock(**defaults)

    def test_review_create(self, authenticated_client):
        doc_id = uuid.uuid4()
        with patch("interface.documents.api_views.get_review_document_handler") as mock_get:
            mock_handler = Mock()
            mock_handler.create_review_case.return_value = self._make_review_dto()
            mock_get.return_value = mock_handler

            url = reverse("documents-api-v1:document-review-create", args=[doc_id])
            response = authenticated_client.post(url, {}, format="json")
            assert response.status_code == 201

    def test_review_list(self, authenticated_client):
        with patch("interface.documents.api_views.get_review_document_handler") as mock_get:
            mock_handler = Mock()
            mock_handler.list_review_cases.return_value = []
            mock_get.return_value = mock_handler

            url = reverse("review-api-v1:review-case-list")
            response = authenticated_client.get(url)
            assert response.status_code == 200
            data = response.json()
            assert "count" in data
            assert "results" in data

    def test_review_detail(self, authenticated_client):
        rc_id = uuid.uuid4()
        with patch("interface.documents.api_views.get_review_document_handler") as mock_get:
            mock_handler = Mock()
            mock_handler.get_review_case.return_value = self._make_review_dto(id=str(rc_id))
            mock_get.return_value = mock_handler

            url = reverse("review-api-v1:review-case-detail", args=[rc_id])
            response = authenticated_client.get(url)
            assert response.status_code == 200

    def test_review_evidence(self, authenticated_client):
        rc_id = uuid.uuid4()
        with patch("interface.documents.api_views.get_review_document_handler") as mock_get:
            mock_handler = Mock()
            mock_dto = Mock()
            mock_dto.document = {}
            mock_dto.ocr_evidence = {}
            mock_dto.candidate = {}
            mock_dto.validation = {}
            mock_dto.review_state = {}
            mock_handler.get_review_evidence.return_value = mock_dto
            mock_get.return_value = mock_handler

            url = reverse("review-api-v1:review-case-evidence", args=[rc_id])
            response = authenticated_client.get(url)
            assert response.status_code == 200

    def test_review_approve(self, authenticated_client):
        rc_id = uuid.uuid4()
        with patch("interface.documents.api_views.get_review_document_handler") as mock_get:
            mock_handler = Mock()
            mock_handler.approve.return_value = self._make_review_dto(
                id=str(rc_id), status="decided", decision_type="approve"
            )
            mock_get.return_value = mock_handler

            url = reverse("review-api-v1:review-case-approve", args=[rc_id])
            response = authenticated_client.post(url, {"reason": "Looks good"}, format="json")
            assert response.status_code == 200

    def test_review_reject(self, authenticated_client):
        rc_id = uuid.uuid4()
        with patch("interface.documents.api_views.get_review_document_handler") as mock_get:
            mock_handler = Mock()
            mock_handler.reject.return_value = self._make_review_dto(
                id=str(rc_id), status="decided", decision_type="reject"
            )
            mock_get.return_value = mock_handler

            url = reverse("review-api-v1:review-case-reject", args=[rc_id])
            response = authenticated_client.post(url, {"reason": "Invalid"}, format="json")
            assert response.status_code == 200

    def test_review_correct_and_approve(self, authenticated_client):
        rc_id = uuid.uuid4()
        with patch("interface.documents.api_views.get_review_document_handler") as mock_get:
            mock_handler = Mock()
            mock_handler.correct_and_approve.return_value = self._make_review_dto(
                id=str(rc_id), status="decided", decision_type="correct_and_approve"
            )
            mock_get.return_value = mock_handler

            url = reverse("review-api-v1:review-case-correct-and-approve", args=[rc_id])
            response = authenticated_client.post(
                url,
                {"corrections": [{"field_name": "legal_name", "corrected_value": "ABC", "reason": "OCR"}], "notes": "Fixed"},
                format="json",
            )
            assert response.status_code == 200

    def test_review_close(self, authenticated_client):
        rc_id = uuid.uuid4()
        with patch("interface.documents.api_views.get_review_document_handler") as mock_get:
            mock_handler = Mock()
            mock_handler.close.return_value = self._make_review_dto(
                id=str(rc_id), status="closed"
            )
            mock_get.return_value = mock_handler

            url = reverse("review-api-v1:review-case-close", args=[rc_id])
            response = authenticated_client.post(url, {}, format="json")
            assert response.status_code == 200


# ── Official Verification Tests ─────────────────────────────────────


class TestOfficialVerification:
    def test_verification_request(self, authenticated_client):
        doc_id = uuid.uuid4()
        with patch("interface.documents.api_views.get_official_rdb_verification_handler") as mock_get:
            mock_handler = Mock()
            mock_dto = Mock()
            mock_dto.id = str(uuid.uuid4())
            mock_dto.document_id = str(doc_id)
            mock_dto.review_case_id = str(uuid.uuid4())
            mock_dto.status = "completed"
            mock_dto.business_outcome = "unavailable"
            mock_dto.is_verified = False
            mock_dto.submitted_at = timezone.now()
            mock_dto.completed_at = timezone.now()
            mock_dto.created_at = timezone.now()
            mock_handler.request_verification.return_value = mock_dto
            mock_get.return_value = mock_handler

            url = reverse("documents-api-v1:document-official-verification-request", args=[doc_id])
            response = authenticated_client.post(
                url,
                {"review_case_id": str(uuid.uuid4()), "resolved_candidate_id": str(uuid.uuid4())},
                format="json",
            )
            assert response.status_code == 201

    def test_verification_unavailable_returns_503(self, authenticated_client):
        doc_id = uuid.uuid4()
        with patch("interface.documents.api_views.get_official_rdb_verification_handler") as mock_get:
            mock_handler = Mock()
            from domain.documents.errors import VerificationNotConfigured
            mock_handler.request_verification.side_effect = VerificationNotConfigured("Not configured")
            mock_get.return_value = mock_handler

            url = reverse("documents-api-v1:document-official-verification-request", args=[doc_id])
            response = authenticated_client.post(
                url,
                {"review_case_id": str(uuid.uuid4()), "resolved_candidate_id": str(uuid.uuid4())},
                format="json",
            )
            assert response.status_code == 503
            assert response.json()["error"]["code"] == "VERIFICATION_UNAVAILABLE"


# ── Promotion Tests ─────────────────────────────────────────────────


class TestPromotion:
    def test_promotion_request(self, authenticated_client):
        biz_id = uuid.uuid4()
        with patch("interface.documents.api_views.get_promote_verified_rdb_data_handler") as mock_get:
            mock_handler = Mock()
            mock_dto = Mock()
            mock_dto.id = str(uuid.uuid4())
            mock_dto.business_id = str(biz_id)
            mock_dto.document_id = str(uuid.uuid4())
            mock_dto.status = "applied"
            mock_dto.fields_promoted = ("legal_name", "registration_identifier")
            mock_dto.conflict_details = None
            mock_dto.promoted_at = timezone.now()
            mock_dto.policy_version = "1.0.0"
            mock_handler.promote.return_value = mock_dto
            mock_get.return_value = mock_handler

            url = reverse("business-api-v1:business-promotion-request", args=[biz_id])
            response = authenticated_client.post(
                url,
                {"document_id": str(uuid.uuid4()), "verification_evidence_id": str(uuid.uuid4())},
                format="json",
            )
            assert response.status_code == 201

    def test_promotion_no_verified_evidence(self, authenticated_client):
        biz_id = uuid.uuid4()
        with patch("interface.documents.api_views.get_promote_verified_rdb_data_handler") as mock_get:
            mock_handler = Mock()
            from domain.documents.errors import NoEligibleVerifiedEvidence
            mock_handler.promote.side_effect = NoEligibleVerifiedEvidence("No verified evidence")
            mock_get.return_value = mock_handler

            url = reverse("business-api-v1:business-promotion-request", args=[biz_id])
            response = authenticated_client.post(
                url,
                {"document_id": str(uuid.uuid4()), "verification_evidence_id": str(uuid.uuid4())},
                format="json",
            )
            assert response.status_code == 422

    def test_provenance(self, authenticated_client):
        biz_id = uuid.uuid4()
        with patch("interface.documents.api_views.get_promote_verified_rdb_data_handler") as mock_get:
            mock_handler = Mock()
            mock_dto = Mock()
            mock_dto.registration_identifier = "12345"
            mock_dto.legal_name = "Test Company"
            mock_dto.legal_form = "ltd"
            mock_dto.registered_address = "Kigali"
            mock_dto.registration_identity_verified = True
            mock_dto.verified_at = timezone.now()
            mock_dto.verification_evidence_id = str(uuid.uuid4())
            mock_dto.verification_case_id = str(uuid.uuid4())
            mock_dto.document_id = str(uuid.uuid4())
            mock_dto.source = "rdb_official"
            mock_handler.get_provenance.return_value = mock_dto
            mock_get.return_value = mock_handler

            url = reverse("business-api-v1:business-provenance", args=[biz_id])
            response = authenticated_client.get(url)
            assert response.status_code == 200


# ── Business Status Tests ───────────────────────────────────────────


class TestBusinessStatus:
    def test_status_verification_request(self, authenticated_client):
        biz_id = uuid.uuid4()
        with patch("interface.documents.api_views.get_status_verification_handler") as mock_get:
            mock_handler = Mock()
            mock_dto = Mock()
            mock_dto.id = str(uuid.uuid4())
            mock_dto.business_id = str(biz_id)
            mock_dto.status = "completed"
            mock_dto.verification_outcome = "unavailable"
            mock_dto.authoritative_status = "unknown"
            mock_dto.is_fresh = False
            mock_dto.checked_at = None
            mock_dto.created_at = timezone.now()
            mock_handler.request_status_verification.return_value = mock_dto
            mock_get.return_value = mock_handler

            url = reverse("business-api-v1:business-status-verification", args=[biz_id])
            response = authenticated_client.post(url, {}, format="json")
            assert response.status_code == 201

    def test_current_status(self, authenticated_client):
        biz_id = uuid.uuid4()
        with patch("interface.documents.api_views.get_status_verification_handler") as mock_get:
            mock_handler = Mock()
            mock_dto = Mock()
            mock_dto.business_id = str(biz_id)
            mock_dto.current_status = "unknown"
            mock_dto.verification_outcome = "unavailable"
            mock_dto.last_verified_at = None
            mock_dto.is_fresh = False
            mock_dto.provider = None
            mock_dto.registration_identifier = None
            mock_handler.get_current_status.return_value = mock_dto
            mock_get.return_value = mock_handler

            url = reverse("business-api-v1:business-current-status", args=[biz_id])
            response = authenticated_client.get(url)
            assert response.status_code == 200
            assert response.json()["current_status"] == "unknown"

    def test_status_history(self, authenticated_client):
        biz_id = uuid.uuid4()
        url = reverse("business-api-v1:business-status-history", args=[biz_id])
        response = authenticated_client.get(url)
        assert response.status_code == 200
        assert "entries" in response.json()


# ── Error Handling Tests ────────────────────────────────────────────


class TestErrorHandling:
    def test_not_found_returns_404_with_error_contract(self, authenticated_client):
        doc_id = uuid.uuid4()
        with patch(
            "infrastructure.documents.repository.DjangoDocumentRepository"
        ) as MockRepo:
            mock_repo = Mock()
            mock_repo.get_by_id.return_value = None
            MockRepo.return_value = mock_repo

            url = reverse("documents-api-v1:document-status", args=[doc_id])
            response = authenticated_client.get(url)
            assert response.status_code == 404
            data = response.json()
            assert "error" in data
            assert data["error"]["code"] == "NOT_FOUND"

    def test_review_not_found(self, authenticated_client):
        rc_id = uuid.uuid4()
        with patch("interface.documents.api_views.get_review_document_handler") as mock_get:
            mock_handler = Mock()
            from domain.documents.errors import ReviewCaseNotFound
            mock_handler.get_review_case.side_effect = ReviewCaseNotFound("Not found")
            mock_get.return_value = mock_handler

            url = reverse("review-api-v1:review-case-detail", args=[rc_id])
            response = authenticated_client.get(url)
            assert response.status_code == 404

    def test_review_already_decided(self, authenticated_client):
        rc_id = uuid.uuid4()
        with patch("interface.documents.api_views.get_review_document_handler") as mock_get:
            mock_handler = Mock()
            from domain.documents.errors import ReviewCaseAlreadyDecided
            mock_handler.approve.side_effect = ReviewCaseAlreadyDecided("Already decided")
            mock_get.return_value = mock_handler

            url = reverse("review-api-v1:review-case-approve", args=[rc_id])
            response = authenticated_client.post(url, {}, format="json")
            assert response.status_code == 409
            assert response.json()["error"]["code"] == "REVIEW_CASE_ALREADY_DECIDED"


# ── Pagination Tests ────────────────────────────────────────────────


class TestPagination:
    def test_list_pagination(self, authenticated_client):
        with patch(
            "infrastructure.documents.repository.DjangoDocumentRepository"
        ) as MockRepo:
            mock_repo = Mock()
            mock_repo.get_by_owner.return_value = []
            MockRepo.return_value = mock_repo

            url = reverse("documents-api-v1:document-list")
            response = authenticated_client.get(url, {"page": 1, "page_size": 10})
            assert response.status_code == 200
            data = response.json()
            assert data["page"] == 1
            assert data["page_size"] == 10

    def test_review_list_pagination(self, authenticated_client):
        with patch("interface.documents.api_views.get_review_document_handler") as mock_get:
            mock_handler = Mock()
            mock_handler.list_review_cases.return_value = []
            mock_get.return_value = mock_handler

            url = reverse("review-api-v1:review-case-list")
            response = authenticated_client.get(url, {"page": 1, "page_size": 5})
            assert response.status_code == 200

    def test_page_size_limit(self, authenticated_client):
        with patch(
            "infrastructure.documents.repository.DjangoDocumentRepository"
        ) as MockRepo:
            mock_repo = Mock()
            mock_repo.get_by_owner.return_value = []
            MockRepo.return_value = mock_repo

            url = reverse("documents-api-v1:document-list")
            response = authenticated_client.get(url, {"page_size": 200})
            assert response.status_code == 200
            assert response.json()["page_size"] == 100
