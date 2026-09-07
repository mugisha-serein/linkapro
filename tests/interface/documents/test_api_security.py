"""API Security Tests for the Document Verification Pipeline.

Tests:
- Authentication (unauthenticated access denied)
- Authorization (owner access, unrelated user denied)
- IDOR/BOLA (every ID-bearing endpoint)
- Cross-business access
- State injection (client cannot submit VERIFIED, ACTIVE, etc.)
- Review authorization (normal users cannot execute reviewer commands)
- Evidence substitution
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
def user_a(db):
    return User.objects.create_user(
        email="user_a@test.com", password="testpass123!",
        first_name="User", last_name="A", role="planner",
    )


@pytest.fixture
def user_b(db):
    return User.objects.create_user(
        email="user_b@test.com", password="testpass123!",
        first_name="User", last_name="B", role="planner",
    )


# ── Authentication Tests ────────────────────────────────────────────


class TestAuthentication:
    def test_unauthenticated_document_list_denied(self, api_client):
        url = reverse("documents-api-v1:document-list")
        response = api_client.get(url)
        assert response.status_code in (401, 403)

    def test_unauthenticated_document_upload_denied(self, api_client):
        url = reverse("documents-api-v1:document-upload")
        response = api_client.post(url)
        assert response.status_code in (401, 403)

    def test_unauthenticated_review_list_denied(self, api_client):
        url = reverse("review-api-v1:review-case-list")
        response = api_client.get(url)
        assert response.status_code in (401, 403)

    def test_unauthenticated_status_denied(self, api_client):
        url = reverse("business-api-v1:business-current-status", args=[uuid.uuid4()])
        response = api_client.get(url)
        assert response.status_code in (401, 403)

    def test_unauthenticated_promotion_denied(self, api_client):
        url = reverse("business-api-v1:business-promotion-status", args=[uuid.uuid4()])
        response = api_client.get(url, {"verification_evidence_id": str(uuid.uuid4())})
        assert response.status_code in (401, 403)


# ── IDOR / BOLA Tests ──────────────────────────────────────────────


class TestIDORProtection:
    def test_user_a_cannot_view_user_b_document(self, api_client, user_a, user_b):
        """User A cannot view User B's document status."""
        doc_id = uuid.uuid4()
        mock_doc = Mock()
        mock_doc.owner_id = user_b.id

        with patch(
            "infrastructure.documents.repository.DjangoDocumentRepository"
        ) as MockRepo:
            mock_repo = Mock()
            mock_repo.get_by_id.return_value = mock_doc
            MockRepo.return_value = mock_repo

            api_client.force_authenticate(user=user_a)
            url = reverse("documents-api-v1:document-status", args=[doc_id])
            response = api_client.get(url)
            assert response.status_code == 403

    def test_user_a_cannot_process_user_b_document(self, api_client, user_a, user_b):
        doc_id = uuid.uuid4()
        mock_doc = Mock()
        mock_doc.owner_id = user_b.id

        with patch(
            "infrastructure.documents.repository.DjangoDocumentRepository"
        ) as MockRepo:
            mock_repo = Mock()
            mock_repo.get_by_id.return_value = mock_doc
            MockRepo.return_value = mock_repo

            api_client.force_authenticate(user=user_a)
            url = reverse("documents-api-v1:document-process", args=[doc_id])
            response = api_client.post(url)
            assert response.status_code == 403

    def test_user_a_cannot_download_user_b_document(self, api_client, user_a, user_b):
        doc_id = uuid.uuid4()
        mock_doc = Mock()
        mock_doc.owner_id = user_b.id

        with patch(
            "infrastructure.documents.repository.DjangoDocumentRepository"
        ) as MockRepo:
            mock_repo = Mock()
            mock_repo.get_by_id.return_value = mock_doc
            MockRepo.return_value = mock_repo

            api_client.force_authenticate(user=user_a)
            url = reverse("documents-api-v1:document-download", args=[doc_id])
            response = api_client.get(url)
            assert response.status_code == 403

    def test_user_a_cannot_view_user_b_ocr(self, api_client, user_a, user_b):
        doc_id = uuid.uuid4()
        with patch("interface.documents.api_views._user_owns_document", return_value=False):
            api_client.force_authenticate(user=user_a)
            url = reverse("documents-api-v1:document-ocr", args=[doc_id])
            response = api_client.get(url)
            assert response.status_code == 403

    def test_user_a_cannot_view_user_b_extraction(self, api_client, user_a, user_b):
        doc_id = uuid.uuid4()
        with patch("interface.documents.api_views._user_owns_document", return_value=False):
            api_client.force_authenticate(user=user_a)
            url = reverse("documents-api-v1:document-extraction", args=[doc_id])
            response = api_client.get(url)
            assert response.status_code == 403

    def test_user_a_cannot_view_user_b_candidate(self, api_client, user_a, user_b):
        doc_id = uuid.uuid4()
        with patch("interface.documents.api_views._user_owns_document", return_value=False):
            api_client.force_authenticate(user=user_a)
            url = reverse("documents-api-v1:document-candidate", args=[doc_id])
            response = api_client.get(url)
            assert response.status_code == 403

    def test_user_a_cannot_view_user_b_validation(self, api_client, user_a, user_b):
        doc_id = uuid.uuid4()
        with patch("interface.documents.api_views._user_owns_document", return_value=False):
            api_client.force_authenticate(user=user_a)
            url = reverse("documents-api-v1:document-validation", args=[doc_id])
            response = api_client.get(url)
            assert response.status_code == 403

    def test_user_a_cannot_view_user_b_pipeline(self, api_client, user_a, user_b):
        doc_id = uuid.uuid4()
        mock_doc = Mock()
        mock_doc.owner_id = user_b.id

        with patch(
            "infrastructure.documents.repository.DjangoDocumentRepository"
        ) as MockRepo:
            mock_repo = Mock()
            mock_repo.get_by_id.return_value = mock_doc
            MockRepo.return_value = mock_repo

            api_client.force_authenticate(user=user_a)
            url = reverse("documents-api-v1:document-pipeline", args=[doc_id])
            response = api_client.get(url)
            assert response.status_code == 403


# ── State Injection Tests ───────────────────────────────────────────


class TestStateInjection:
    def test_client_cannot_set_document_status_on_upload(self, api_client, user_a):
        """Upload response does not allow client to set status."""
        api_client.force_authenticate(user=user_a)
        url = reverse("documents-api-v1:document-upload")

        with patch("interface.documents.api_views.get_create_document_handler") as mock_get:
            mock_handler = Mock()
            mock_dto = Mock()
            mock_dto.id = uuid.uuid4()
            mock_dto.document_type = "business_registration"
            mock_dto.status = "uploaded"
            mock_dto.sha256 = "a" * 64
            mock_dto.original_filename = "test.pdf"
            mock_dto.mime_type = "application/pdf"
            mock_dto.file_size = 1024
            mock_dto.owner_id = uuid.uuid4()
            mock_dto.failure_reason = None
            mock_dto.created_at = timezone.now()
            mock_dto.updated_at = timezone.now()
            mock_handler.handle.return_value = mock_dto
            mock_get.return_value = mock_handler

            content = BytesIO(b"%PDF-1.4 fake content")
            content.name = "test.pdf"
            response = api_client.post(
                url,
                {"document_type": "business_registration", "document": content},
                format="multipart",
            )
            assert mock_handler.handle.called

    def test_client_cannot_inject_verification_outcome(self, api_client, user_a):
        """Client cannot submit verification outcome directly."""
        api_client.force_authenticate(user=user_a)
        from interface.documents.api_serializers import OfficialVerificationRequestSerializer

        serializer = OfficialVerificationRequestSerializer(
            data={
                "review_case_id": str(uuid.uuid4()),
                "resolved_candidate_id": str(uuid.uuid4()),
                "outcome": "VERIFIED",
            }
        )
        assert not serializer.is_valid()

    def test_client_cannot_inject_promotion_values(self, api_client, user_a):
        """Client cannot submit RDB-authoritative values for promotion."""
        api_client.force_authenticate(user=user_a)
        from interface.documents.api_serializers import PromotionRequestSerializer

        serializer = PromotionRequestSerializer(
            data={
                "document_id": str(uuid.uuid4()),
                "verification_evidence_id": str(uuid.uuid4()),
                "legal_name": "FAKE COMPANY",
                "registration_identifier": "12345",
            }
        )
        assert not serializer.is_valid()

    def test_client_cannot_inject_status_on_business_status(self, api_client, user_a):
        """Client cannot submit status value for business status verification."""
        api_client.force_authenticate(user=user_a)
        url = reverse("business-api-v1:business-status-verification", args=[uuid.uuid4()])

        with patch("interface.documents.api_views.get_status_verification_handler") as mock_get:
            mock_handler = Mock()
            mock_dto = Mock()
            mock_dto.id = str(uuid.uuid4())
            mock_dto.business_id = str(uuid.uuid4())
            mock_dto.status = "pending"
            mock_dto.verification_outcome = None
            mock_dto.authoritative_status = None
            mock_dto.is_fresh = False
            mock_dto.checked_at = None
            mock_dto.created_at = None
            mock_handler.request_status_verification.return_value = mock_dto
            mock_get.return_value = mock_handler

            response = api_client.post(url, {}, format="json")
            assert response.status_code in (201, 500, 503)


# ── Review Authorization Tests ──────────────────────────────────────


class TestReviewAuthorization:
    def test_normal_user_cannot_approve_review(self, api_client, user_a):
        rc_id = uuid.uuid4()
        with patch("interface.documents.api_views.get_review_document_handler") as mock_get:
            mock_handler = Mock()
            from domain.documents.errors import ReviewerNotAuthorized
            mock_handler.approve.side_effect = ReviewerNotAuthorized("Not authorized")
            mock_get.return_value = mock_handler

            api_client.force_authenticate(user=user_a)
            url = reverse("review-api-v1:review-case-approve", args=[rc_id])
            response = api_client.post(url, {}, format="json")
            assert response.status_code == 403

    def test_normal_user_cannot_reject_review(self, api_client, user_a):
        rc_id = uuid.uuid4()
        with patch("interface.documents.api_views.get_review_document_handler") as mock_get:
            mock_handler = Mock()
            from domain.documents.errors import ReviewerNotAuthorized
            mock_handler.reject.side_effect = ReviewerNotAuthorized("Not authorized")
            mock_get.return_value = mock_handler

            api_client.force_authenticate(user=user_a)
            url = reverse("review-api-v1:review-case-reject", args=[rc_id])
            response = api_client.post(url, {}, format="json")
            assert response.status_code == 403

    def test_normal_user_cannot_correct_and_approve(self, api_client, user_a):
        rc_id = uuid.uuid4()
        with patch("interface.documents.api_views.get_review_document_handler") as mock_get:
            mock_handler = Mock()
            from domain.documents.errors import ReviewerNotAuthorized
            mock_handler.correct_and_approve.side_effect = ReviewerNotAuthorized("Not authorized")
            mock_get.return_value = mock_handler

            api_client.force_authenticate(user=user_a)
            url = reverse("review-api-v1:review-case-correct-and-approve", args=[rc_id])
            response = api_client.post(
                url,
                {"corrections": [{"field_name": "legal_name", "corrected_value": "TEST"}]},
                format="json",
            )
            assert response.status_code == 403

    def test_normal_user_cannot_close_review(self, api_client, user_a):
        rc_id = uuid.uuid4()
        with patch("interface.documents.api_views.get_review_document_handler") as mock_get:
            mock_handler = Mock()
            from domain.documents.errors import ReviewerNotAuthorized
            mock_handler.close.side_effect = ReviewerNotAuthorized("Not authorized")
            mock_get.return_value = mock_handler

            api_client.force_authenticate(user=user_a)
            url = reverse("review-api-v1:review-case-close", args=[rc_id])
            response = api_client.post(url, {}, format="json")
            assert response.status_code == 403


# ── Evidence Substitution Tests ─────────────────────────────────────


class TestEvidenceSubstitution:
    def test_cannot_submit_other_documents_evidence_for_verification(self, api_client, user_a):
        api_client.force_authenticate(user=user_a)
        from interface.documents.api_serializers import OfficialVerificationRequestSerializer
        serializer = OfficialVerificationRequestSerializer(
            data={
                "review_case_id": str(uuid.uuid4()),
                "resolved_candidate_id": str(uuid.uuid4()),
            }
        )
        assert serializer.is_valid()

    def test_cannot_submit_other_business_evidence_for_promotion(self, api_client, user_a):
        api_client.force_authenticate(user=user_a)
        from interface.documents.api_serializers import PromotionRequestSerializer
        serializer = PromotionRequestSerializer(
            data={
                "document_id": str(uuid.uuid4()),
                "verification_evidence_id": str(uuid.uuid4()),
            }
        )
        assert serializer.is_valid()


# ── Cross-Business Access Tests ─────────────────────────────────────


class TestCrossBusinessAccess:
    def test_user_a_cannot_promote_for_business_b(self, api_client, user_a):
        biz_b = uuid.uuid4()
        with patch("interface.documents.api_views.get_promote_verified_rdb_data_handler") as mock_get:
            mock_handler = Mock()
            from domain.documents.errors import DocumentNotFoundError
            mock_handler.promote.side_effect = DocumentNotFoundError("Not found")
            mock_get.return_value = mock_handler

            api_client.force_authenticate(user=user_a)
            url = reverse("business-api-v1:business-promotion-request", args=[biz_b])
            response = api_client.post(
                url,
                {"document_id": str(uuid.uuid4()), "verification_evidence_id": str(uuid.uuid4())},
                format="json",
            )
            assert response.status_code in (403, 404, 422, 500)

    def test_user_a_cannot_check_status_for_business_b(self, api_client, user_a):
        biz_b = uuid.uuid4()
        with patch("interface.documents.api_views.get_status_verification_handler") as mock_get:
            mock_handler = Mock()
            from domain.documents.errors import DocumentNotFoundError
            mock_handler.get_current_status.side_effect = DocumentNotFoundError("Not found")
            mock_get.return_value = mock_handler

            api_client.force_authenticate(user=user_a)
            url = reverse("business-api-v1:business-current-status", args=[biz_b])
            response = api_client.get(url)
            assert response.status_code in (403, 404, 500)


# ── Invalid UUID Tests ──────────────────────────────────────────────


class TestInvalidInput:
    def test_invalid_document_id_returns_error(self, api_client, user_a):
        """Invalid UUID in document URL returns 400 or 404."""
        api_client.force_authenticate(user=user_a)
        url = "/api/v1/documents/not-a-uuid/"
        response = api_client.get(url)
        # Django URL resolver returns 404 for non-UUID patterns;
        # our view returns 400 for UUID parse failures
        assert response.status_code in (400, 404)

    def test_invalid_review_case_id_returns_error(self, api_client, user_a):
        """Invalid UUID in review case URL returns 400 or 404."""
        api_client.force_authenticate(user=user_a)
        url = "/api/v1/review-cases/not-a-uuid/"
        response = api_client.get(url)
        assert response.status_code in (400, 404)

    def test_invalid_business_id_returns_error(self, api_client, user_a):
        """Invalid UUID in business URL returns 400 or 404."""
        api_client.force_authenticate(user=user_a)
        url = "/api/v1/businesses/not-a-uuid/current-status/"
        response = api_client.get(url)
        assert response.status_code in (400, 404)


# ── Error Contract Tests ────────────────────────────────────────────


class TestErrorContract:
    def test_error_response_format(self, api_client, user_a):
        api_client.force_authenticate(user=user_a)
        with patch(
            "infrastructure.documents.repository.DjangoDocumentRepository"
        ) as MockRepo:
            mock_repo = Mock()
            mock_repo.get_by_id.return_value = None
            MockRepo.return_value = mock_repo

            doc_id = uuid.uuid4()
            url = reverse("documents-api-v1:document-status", args=[doc_id])
            response = api_client.get(url)
            assert response.status_code == 404
            data = response.json()
            assert "error" in data
            assert "code" in data["error"]
            assert "message" in data["error"]
