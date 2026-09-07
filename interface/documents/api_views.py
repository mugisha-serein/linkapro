"""API Views for the Document Verification Pipeline.

These views follow the Interface → Application → Domain → Infrastructure
architecture. Views must:

1. Authenticate request
2. Validate serializer
3. Obtain actor identity
4. Invoke Application command/query
5. Map DTO to serializer
6. Return response

Views must NOT:
- Perform business logic
- Query ORM models directly for business operations
- Call Celery directly
- Call RDB/OCR directly
- Mutate domain entities
"""

from __future__ import annotations

import logging
import uuid

from django.db import transaction
from rest_framework import status as http_status
from rest_framework.exceptions import APIException
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from domain.documents.errors import (
    DocumentAuthorizationError,
    DocumentIntegrityError,
    DocumentNotFoundError,
    DocumentValidationError,
    InvalidDocumentTransition,
    InvalidReviewTransition,
    InvalidVerificationTransition,
    InvalidPromotionTransition,
    NoEligibleVerifiedEvidence,
    PromotionAlreadyApplied,
    PromotionConflict,
    PromotionNotEligible,
    ReviewCaseAlreadyDecided,
    ReviewCaseNotFound,
    ReviewCaseNotAssigned,
    ReviewCorrectionValidationFailed,
    ReviewerNotAuthorized,
    VerificationAlreadyCompleted,
    VerificationNotConfigured,
)

from .api_serializers import (
    BusinessCurrentStatusSerializer,
    CandidateSerializer,
    DocumentProcessSerializer,
    DocumentSerializer,
    DocumentStatusSerializer,
    DocumentUploadSerializer,
    ExtractionRunSerializer,
    OCREvidenceSerializer,
    OfficialVerificationRequestSerializer,
    PipelineStatusSerializer,
    ProvenanceSerializer,
    PromotionRequestSerializer,
    PromotionSerializer,
    ReviewAssignSerializer,
    ReviewCaseSerializer,
    ReviewCorrectionsInputSerializer,
    ReviewDecisionInputSerializer,
    ReviewEvidenceSerializer,
    StatusHistoryEntrySerializer,
    StatusVerificationCaseSerializer,
    ValidationFieldResultSerializer,
    ValidationFindingSerializer,
    ValidationRunSerializer,
    VerificationCaseSerializer,
    VerificationEvidenceSerializer,
)
from .api_services import (
    get_create_document_handler,
    get_document_query_handler,
    get_document_list_handler,
    get_official_rdb_verification_handler,
    get_pipeline_status_handler,
    get_process_document_handler,
    get_promote_verified_rdb_data_handler,
    get_review_document_handler,
    get_status_verification_handler,
    get_validation_query_handler,
)

logger = logging.getLogger(__name__)


# ── Error mapping ───────────────────────────────────────────────────

_ERROR_MAP: dict[type[Exception], tuple[int, str]] = {
    DocumentNotFoundError: (404, "RESOURCE_NOT_FOUND"),
    DocumentAuthorizationError: (403, "FORBIDDEN"),
    ReviewerNotAuthorized: (403, "REVIEWER_NOT_AUTHORIZED"),
    ReviewCaseNotFound: (404, "REVIEW_CASE_NOT_FOUND"),
    ReviewCaseAlreadyDecided: (409, "REVIEW_CASE_ALREADY_DECIDED"),
    ReviewCaseNotAssigned: (403, "REVIEW_CASE_NOT_ASSIGNED"),
    ReviewCorrectionValidationFailed: (422, "CORRECTION_VALIDATION_FAILED"),
    InvalidReviewTransition: (409, "INVALID_REVIEW_TRANSITION"),
    InvalidVerificationTransition: (409, "INVALID_VERIFICATION_TRANSITION"),
    VerificationAlreadyCompleted: (409, "VERIFICATION_ALREADY_COMPLETED"),
    VerificationNotConfigured: (503, "VERIFICATION_UNAVAILABLE"),
    NoEligibleVerifiedEvidence: (422, "NO_ELIGIBLE_VERIFIED_EVIDENCE"),
    PromotionAlreadyApplied: (409, "PROMOTION_ALREADY_APPLIED"),
    PromotionConflict: (409, "PROMOTION_CONFLICT"),
    PromotionNotEligible: (422, "PROMOTION_NOT_ELIGIBLE"),
    InvalidPromotionTransition: (409, "INVALID_PROMOTION_TRANSITION"),
    DocumentValidationError: (422, "DOCUMENT_VALIDATION_FAILED"),
    InvalidDocumentTransition: (409, "INVALID_DOCUMENT_TRANSITION"),
    DocumentIntegrityError: (422, "DOCUMENT_INTEGRITY_ERROR"),
}


def _error_response(exc: Exception) -> Response:
    """Map application exceptions to consistent API error responses."""
    if isinstance(exc, APIException):
        return Response(
            {"error": {"code": "DRF_ERROR", "message": str(exc)}},
            status=exc.status_code,
        )

    for exc_type, (code, error_code) in _ERROR_MAP.items():
        if isinstance(exc, exc_type):
            return Response(
                {"error": {"code": error_code, "message": str(exc)}},
                status=code,
            )

    logger.exception("Unhandled exception in API view")
    return Response(
        {
            "error": {
                "code": "INTERNAL_ERROR",
                "message": "An unexpected error occurred.",
            }
        },
        status=500,
    )


# ── Document Views ──────────────────────────────────────────────────


class DocumentUploadView(APIView):
    """Upload a new verification document.

    POST /api/v1/documents/
    """

    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request):
        serializer = DocumentUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        uploaded_file = request.FILES.get("document")
        if not uploaded_file:
            return Response(
                {"error": {"code": "NO_DOCUMENT", "message": "No document file provided."}},
                status=400,
            )

        # Basic file validation (PDF only)
        content_type = getattr(uploaded_file, "content_type", "") or ""
        filename = uploaded_file.name or ""
        if content_type != "application/pdf" or not filename.lower().endswith(".pdf"):
            return Response(
                {
                    "error": {
                        "code": "UNSUPPORTED_FILE_TYPE",
                        "message": "Only PDF files are accepted for verification documents.",
                    }
                },
                status=400,
            )

        from application.documents.create_document import CreateDocumentCommand

        # For the API, we use the actor's ID as both actor and owner.
        # The handler enforces authorization.
        owner_id = request.user.id

        cmd = CreateDocumentCommand(
            actor_id=request.user.id,
            owner_id=owner_id,
            document_type=serializer.validated_data["document_type"],
            original_filename=filename,
            mime_type=content_type,
            file_size=uploaded_file.size,
            file_obj=uploaded_file,
        )

        handler = get_create_document_handler()
        try:
            doc_dto = handler.handle(cmd)
        except Exception as exc:
            return _error_response(exc)

        # Schedule processing via Celery AFTER the transaction commits.
        document_id = str(doc_dto.id)
        transaction.on_commit(
            lambda: _schedule_document_processing(document_id)
        )

        return Response(
            DocumentSerializer(doc_dto).data,
            status=201,
        )


def _schedule_document_processing(document_id: str) -> None:
    """Schedule the processing task via Celery."""
    try:
        from tasks.canonical_document_tasks import process_document_task

        process_document_task.delay(document_id)
    except Exception:
        logger.exception(
            "Failed to schedule document processing task.",
            extra={"document_id": document_id},
        )


class DocumentStatusView(APIView):
    """Get document status.

    GET /api/v1/documents/{document_id}/
    """

    permission_classes = [IsAuthenticated]

    def get(self, request, document_id):
        doc_id = _parse_uuid(document_id)
        if doc_id is None:
            return _invalid_uuid_response()

        from infrastructure.documents.repository import DjangoDocumentRepository
        from application.documents.dtos import DocumentDTO

        repo = DjangoDocumentRepository()
        document = repo.get_by_id(doc_id)
        if document is None:
            return _not_found_response("Document not found.")

        # Authorization check: verify user owns the document
        if document.owner_id != request.user.id:
            return Response(
                {"error": {"code": "FORBIDDEN", "message": "Not authorized to view this document."}},
                status=403,
            )

        doc_dto = DocumentDTO.from_domain(document)
        return Response(DocumentStatusSerializer(doc_dto).data)


class DocumentProcessView(APIView):
    """Request document processing.

    POST /api/v1/documents/{document_id}/process
    """

    permission_classes = [IsAuthenticated]

    def post(self, request, document_id):
        doc_id = _parse_uuid(document_id)
        if doc_id is None:
            return _invalid_uuid_response()

        # Verify ownership
        from infrastructure.documents.repository import DjangoDocumentRepository

        repo = DjangoDocumentRepository()
        document = repo.get_by_id(doc_id)
        if document is None:
            return _not_found_response("Document not found.")

        if document.owner_id != request.user.id:
            return Response(
                {"error": {"code": "FORBIDDEN", "message": "Not authorized."}},
                status=403,
            )

        # Schedule processing
        transaction.on_commit(
            lambda: _schedule_document_processing(str(doc_id))
        )

        return Response(
            {"status": "processing_queued", "document_id": str(doc_id)},
            status=202,
        )


class DocumentPipelineView(APIView):
    """Get consolidated pipeline status.

    GET /api/v1/documents/{document_id}/pipeline
    """

    permission_classes = [IsAuthenticated]

    def get(self, request, document_id):
        doc_id = _parse_uuid(document_id)
        if doc_id is None:
            return _invalid_uuid_response()

        from infrastructure.documents.repository import DjangoDocumentRepository

        repo = DjangoDocumentRepository()
        document = repo.get_by_id(doc_id)
        if document is None:
            return _not_found_response("Document not found.")

        if document.owner_id != request.user.id:
            return Response(
                {"error": {"code": "FORBIDDEN", "message": "Not authorized."}},
                status=403,
            )

        # Build pipeline status via Application query
        handler = get_document_query_handler()
        pipeline_dto = handler.get_pipeline_status(doc_id)
        return Response(PipelineStatusSerializer(pipeline_dto).data)


class DocumentDownloadView(APIView):
    """Secure document download.

    GET /api/v1/documents/{document_id}/download
    """

    permission_classes = [IsAuthenticated]

    def get(self, request, document_id):
        doc_id = _parse_uuid(document_id)
        if doc_id is None:
            return _invalid_uuid_response()

        from infrastructure.documents.repository import DjangoDocumentRepository

        repo = DjangoDocumentRepository()
        document = repo.get_by_id(doc_id)
        if document is None:
            return _not_found_response("Document not found.")

        if document.owner_id != request.user.id:
            return Response(
                {"error": {"code": "FORBIDDEN", "message": "Not authorized."}},
                status=403,
            )

        # Retrieve document from storage
        try:
            from infrastructure.adapters.document_storage import CloudinaryDocumentStorage

            storage = CloudinaryDocumentStorage()
            file_obj = storage.retrieve(document.storage_reference)
            from django.http import FileResponse

            response = FileResponse(file_obj, content_type=document.mime_type)
            # Sanitize filename for Content-Disposition
            safe_filename = _sanitize_filename(document.original_filename)
            response["Content-Disposition"] = (
                f'attachment; filename="{safe_filename}"'
            )
            return response
        except Exception:
            return Response(
                {"error": {"code": "STORAGE_ERROR", "message": "Could not retrieve document."}},
                status=500,
            )


class DocumentListView(APIView):
    """List documents for the current user.

    GET /api/v1/documents/
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        owner_id = request.user.id
        doc_status = request.query_params.get("status")
        page = int(request.query_params.get("page", 1))
        page_size = min(int(request.query_params.get("page_size", 20)), 100)

        from infrastructure.documents.repository import DjangoDocumentRepository

        repo = DjangoDocumentRepository()
        documents = repo.get_by_owner(owner_id)

        # Filter by status
        if doc_status:
            documents = [d for d in documents if d.status.value == doc_status]

        total = len(documents)
        start = (page - 1) * page_size
        end = start + page_size
        page_docs = documents[start:end]

        from application.documents.dtos import DocumentDTO

        results = [DocumentStatusSerializer(DocumentDTO.from_domain(d)).data for d in page_docs]

        return Response(
            {
                "count": total,
                "page": page,
                "page_size": page_size,
                "results": results,
            }
        )


# ── OCR Views ───────────────────────────────────────────────────────


class DocumentOCREvidenceView(APIView):
    """Get OCR evidence for a document.

    GET /api/v1/documents/{document_id}/ocr
    """

    permission_classes = [IsAuthenticated]

    def get(self, request, document_id):
        doc_id = _parse_uuid(document_id)
        if doc_id is None:
            return _invalid_uuid_response()

        if not _user_owns_document(request.user.id, doc_id):
            return _not_authorized_response()

        handler = get_document_query_handler()
        dto = handler.get_ocr_evidence(doc_id)
        if dto is None:
            return _not_found_response("No OCR evidence found for this document.")

        return Response(OCREvidenceSerializer(dto).data)


class DocumentOCRPagesView(APIView):
    """Get OCR pages for a document.

    GET /api/v1/documents/{document_id}/ocr/pages
    """

    permission_classes = [IsAuthenticated]

    def get(self, request, document_id):
        doc_id = _parse_uuid(document_id)
        if doc_id is None:
            return _invalid_uuid_response()

        if not _user_owns_document(request.user.id, doc_id):
            return _not_authorized_response()

        handler = get_document_query_handler()
        dto = handler.get_ocr_evidence(doc_id)
        if dto is None:
            return _not_found_response("No OCR evidence found.")

        return Response({"pages": dto.pages})


# ── Extraction Views ────────────────────────────────────────────────


class DocumentExtractionView(APIView):
    """Get extraction run for a document.

    GET /api/v1/documents/{document_id}/extraction
    """

    permission_classes = [IsAuthenticated]

    def get(self, request, document_id):
        doc_id = _parse_uuid(document_id)
        if doc_id is None:
            return _invalid_uuid_response()

        if not _user_owns_document(request.user.id, doc_id):
            return _not_authorized_response()

        handler = get_document_query_handler()
        dto = handler.get_extraction_run(doc_id)
        if dto is None:
            return _not_found_response("No extraction run found.")

        return Response(ExtractionRunSerializer(dto).data)


class DocumentCandidateView(APIView):
    """Get extracted candidate for a document.

    GET /api/v1/documents/{document_id}/candidate
    """

    permission_classes = [IsAuthenticated]

    def get(self, request, document_id):
        doc_id = _parse_uuid(document_id)
        if doc_id is None:
            return _invalid_uuid_response()

        if not _user_owns_document(request.user.id, doc_id):
            return _not_authorized_response()

        handler = get_document_query_handler()
        dto = handler.get_candidate(doc_id)
        if dto is None:
            return _not_found_response("No candidate data found.")

        return Response(CandidateSerializer(dto).data)


# ── Validation Views ────────────────────────────────────────────────


class DocumentValidationView(APIView):
    """Get validation data for a document.

    GET /api/v1/documents/{document_id}/validation
    """

    permission_classes = [IsAuthenticated]

    def get(self, request, document_id):
        doc_id = _parse_uuid(document_id)
        if doc_id is None:
            return _invalid_uuid_response()

        if not _user_owns_document(request.user.id, doc_id):
            return _not_authorized_response()

        handler = get_document_query_handler()
        dto = handler.get_validation(doc_id)

        data = {
            "run": ValidationRunSerializer(dto.run).data if dto.run else None,
            "findings": ValidationFindingSerializer(dto.findings, many=True).data,
            "field_results": ValidationFieldResultSerializer(dto.field_results, many=True).data,
        }

        return Response(data)


class DocumentValidationHistoryView(APIView):
    """Get validation history for a document.

    GET /api/v1/documents/{document_id}/validation/history
    """

    permission_classes = [IsAuthenticated]

    def get(self, request, document_id):
        doc_id = _parse_uuid(document_id)
        if doc_id is None:
            return _invalid_uuid_response()

        if not _user_owns_document(request.user.id, doc_id):
            return _not_authorized_response()

        handler = get_document_query_handler()
        runs = handler.get_validation_history(doc_id)
        return Response(
            {"runs": ValidationRunSerializer(runs, many=True).data}
        )


# ── Review Views ────────────────────────────────────────────────────


class ReviewCaseCreateView(APIView):
    """Create a review case for a document.

    POST /api/v1/documents/{document_id}/review
    """

    permission_classes = [IsAuthenticated]

    def post(self, request, document_id):
        doc_id = _parse_uuid(document_id)
        if doc_id is None:
            return _invalid_uuid_response()

        from application.documents.review_document import CreateReviewCaseCommand

        cmd = CreateReviewCaseCommand(
            document_id=doc_id,
            validation_run_id=uuid.uuid4(),  # Will be resolved by handler
            extraction_run_id=uuid.uuid4(),
            processing_run_id=uuid.uuid4(),
            actor_id=request.user.id,
        )

        handler = get_review_document_handler()
        try:
            dto = handler.create_review_case(cmd)
        except Exception as exc:
            return _error_response(exc)

        return Response(ReviewCaseSerializer(dto).data, status=201)


class ReviewCaseListView(APIView):
    """List review cases.

    GET /api/v1/review-cases/
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        from application.documents.review_document import ListReviewCasesQuery

        review_status = request.query_params.get("status")
        assigned_reviewer_id = request.query_params.get("assigned_reviewer_id")
        page = int(request.query_params.get("page", 1))
        page_size = min(int(request.query_params.get("page_size", 20)), 100)
        offset = (page - 1) * page_size

        query = ListReviewCasesQuery(
            status=review_status,
            actor_id=request.user.id,
            offset=offset,
            limit=page_size,
        )

        handler = get_review_document_handler()
        try:
            dtos = handler.list_review_cases(query)
        except Exception as exc:
            return _error_response(exc)

        return Response(
            {
                "count": len(dtos),
                "page": page,
                "page_size": page_size,
                "results": ReviewCaseSerializer(dtos, many=True).data,
            }
        )


class ReviewCaseDetailView(APIView):
    """Get a review case.

    GET /api/v1/review-cases/{review_case_id}/
    """

    permission_classes = [IsAuthenticated]

    def get(self, request, review_case_id):
        rc_id = _parse_uuid(review_case_id)
        if rc_id is None:
            return _invalid_uuid_response()

        from application.documents.review_document import GetReviewCaseQuery

        query = GetReviewCaseQuery(review_case_id=rc_id, actor_id=request.user.id)
        handler = get_review_document_handler()
        try:
            dto = handler.get_review_case(query)
        except Exception as exc:
            return _error_response(exc)

        return Response(ReviewCaseSerializer(dto).data)


class ReviewCaseEvidenceView(APIView):
    """Get review evidence for a case.

    GET /api/v1/review-cases/{review_case_id}/evidence
    """

    permission_classes = [IsAuthenticated]

    def get(self, request, review_case_id):
        rc_id = _parse_uuid(review_case_id)
        if rc_id is None:
            return _invalid_uuid_response()

        from application.documents.review_document import GetReviewEvidenceQuery

        query = GetReviewEvidenceQuery(review_case_id=rc_id, actor_id=request.user.id)
        handler = get_review_document_handler()
        try:
            dto = handler.get_review_evidence(query)
        except Exception as exc:
            return _error_response(exc)

        return Response(ReviewEvidenceSerializer(dto).data)


class ReviewCaseAssignView(APIView):
    """Assign a reviewer.

    POST /api/v1/review-cases/{review_case_id}/assign
    """

    permission_classes = [IsAuthenticated]

    def post(self, request, review_case_id):
        rc_id = _parse_uuid(review_case_id)
        if rc_id is None:
            return _invalid_uuid_response()

        serializer = ReviewAssignSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        from application.documents.review_document import AssignReviewCaseCommand

        cmd = AssignReviewCaseCommand(
            review_case_id=rc_id,
            reviewer_id=serializer.validated_data["reviewer_id"],
            actor_id=request.user.id,
        )

        handler = get_review_document_handler()
        try:
            dto = handler.assign_reviewer(cmd)
        except Exception as exc:
            return _error_response(exc)

        return Response(ReviewCaseSerializer(dto).data)


class ReviewCaseStartView(APIView):
    """Start a review.

    POST /api/v1/review-cases/{review_case_id}/start
    """

    permission_classes = [IsAuthenticated]

    def post(self, request, review_case_id):
        rc_id = _parse_uuid(review_case_id)
        if rc_id is None:
            return _invalid_uuid_response()

        from application.documents.review_document import StartReviewCommand

        cmd = StartReviewCommand(review_case_id=rc_id, actor_id=request.user.id)
        handler = get_review_document_handler()
        try:
            dto = handler.start_review(cmd)
        except Exception as exc:
            return _error_response(exc)

        return Response(ReviewCaseSerializer(dto).data)


class ReviewCaseApproveView(APIView):
    """Approve a review case.

    POST /api/v1/review-cases/{review_case_id}/approve
    """

    permission_classes = [IsAuthenticated]

    def post(self, request, review_case_id):
        rc_id = _parse_uuid(review_case_id)
        if rc_id is None:
            return _invalid_uuid_response()

        serializer = ReviewDecisionInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        from application.documents.review_document import ApproveReviewCaseCommand

        cmd = ApproveReviewCaseCommand(
            review_case_id=rc_id,
            actor_id=request.user.id,
            reason=serializer.validated_data.get("reason", ""),
            notes=serializer.validated_data.get("notes", ""),
        )

        handler = get_review_document_handler()
        try:
            dto = handler.approve(cmd)
        except Exception as exc:
            return _error_response(exc)

        return Response(ReviewCaseSerializer(dto).data)


class ReviewCaseCorrectAndApproveView(APIView):
    """Correct and approve a review case.

    POST /api/v1/review-cases/{review_case_id}/correct-and-approve
    """

    permission_classes = [IsAuthenticated]

    def post(self, request, review_case_id):
        rc_id = _parse_uuid(review_case_id)
        if rc_id is None:
            return _invalid_uuid_response()

        serializer = ReviewCorrectionsInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        from application.documents.review_document import (
            CorrectAndApproveReviewCaseCommand,
            ReviewCorrectionData,
        )

        corrections = tuple(
            ReviewCorrectionData(
                field_name=c["field_name"],
                corrected_value=c.get("corrected_value"),
                reason=c.get("reason", ""),
            )
            for c in serializer.validated_data["corrections"]
        )

        cmd = CorrectAndApproveReviewCaseCommand(
            review_case_id=rc_id,
            actor_id=request.user.id,
            corrections=corrections,
            reason=serializer.validated_data.get("reason", ""),
            notes=serializer.validated_data.get("notes", ""),
        )

        handler = get_review_document_handler()
        try:
            dto = handler.correct_and_approve(cmd)
        except Exception as exc:
            return _error_response(exc)

        return Response(ReviewCaseSerializer(dto).data)


class ReviewCaseRejectView(APIView):
    """Reject a review case.

    POST /api/v1/review-cases/{review_case_id}/reject
    """

    permission_classes = [IsAuthenticated]

    def post(self, request, review_case_id):
        rc_id = _parse_uuid(review_case_id)
        if rc_id is None:
            return _invalid_uuid_response()

        serializer = ReviewDecisionInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        from application.documents.review_document import RejectReviewCaseCommand

        cmd = RejectReviewCaseCommand(
            review_case_id=rc_id,
            actor_id=request.user.id,
            reason=serializer.validated_data.get("reason", ""),
            notes=serializer.validated_data.get("notes", ""),
        )

        handler = get_review_document_handler()
        try:
            dto = handler.reject(cmd)
        except Exception as exc:
            return _error_response(exc)

        return Response(ReviewCaseSerializer(dto).data)


class ReviewCaseCloseView(APIView):
    """Close a review case.

    POST /api/v1/review-cases/{review_case_id}/close
    """

    permission_classes = [IsAuthenticated]

    def post(self, request, review_case_id):
        rc_id = _parse_uuid(review_case_id)
        if rc_id is None:
            return _invalid_uuid_response()

        from application.documents.review_document import CloseReviewCaseCommand

        cmd = CloseReviewCaseCommand(review_case_id=rc_id, actor_id=request.user.id)
        handler = get_review_document_handler()
        try:
            dto = handler.close(cmd)
        except Exception as exc:
            return _error_response(exc)

        return Response(ReviewCaseSerializer(dto).data)


# ── Official Verification Views ─────────────────────────────────────


class OfficialVerificationRequestView(APIView):
    """Request official RDB verification.

    POST /api/v1/documents/{document_id}/official-verification
    """

    permission_classes = [IsAuthenticated]

    def post(self, request, document_id):
        doc_id = _parse_uuid(document_id)
        if doc_id is None:
            return _invalid_uuid_response()

        serializer = OfficialVerificationRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        from application.documents.verify_rdb_official import (
            RequestOfficialRDBVerificationCommand,
        )

        cmd = RequestOfficialRDBVerificationCommand(
            document_id=doc_id,
            review_case_id=serializer.validated_data["review_case_id"],
            resolved_candidate_id=serializer.validated_data["resolved_candidate_id"],
            actor_id=request.user.id,
        )

        handler = get_official_rdb_verification_handler()
        try:
            dto = handler.request_verification(cmd)
        except Exception as exc:
            return _error_response(exc)

        return Response(VerificationCaseSerializer(dto).data, status=201)


class OfficialVerificationDetailView(APIView):
    """Get official verification status.

    GET /api/v1/documents/{document_id}/official-verification
    """

    permission_classes = [IsAuthenticated]

    def get(self, request, document_id):
        doc_id = _parse_uuid(document_id)
        if doc_id is None:
            return _invalid_uuid_response()

        if not _user_owns_document(request.user.id, doc_id):
            return _not_authorized_response()

        from application.documents.verify_rdb_official import (
            GetDocumentVerificationQuery,
        )

        query = GetDocumentVerificationQuery(
            document_id=doc_id, actor_id=request.user.id
        )
        handler = get_official_rdb_verification_handler()
        try:
            dto = handler.get_document_verification(query)
        except Exception as exc:
            return _error_response(exc)

        if dto is None:
            return _not_found_response("No verification case found.")

        return Response(VerificationCaseSerializer(dto).data)


class OfficialVerificationRetryView(APIView):
    """Retry official RDB verification.

    POST /api/v1/documents/{document_id}/official-verification/retry
    """

    permission_classes = [IsAuthenticated]

    def post(self, request, document_id):
        doc_id = _parse_uuid(document_id)
        if doc_id is None:
            return _invalid_uuid_response()

        from application.documents.verify_rdb_official import (
            GetDocumentVerificationQuery,
            RetryRDBVerificationCommand,
        )

        # Find the most recent failed verification case via Application query
        handler = get_official_rdb_verification_handler()
        verification_dto = handler.get_document_verification(
            GetDocumentVerificationQuery(document_id=doc_id, actor_id=request.user.id)
        )
        if verification_dto is None or verification_dto.status != "failed":
            return _not_found_response("No failed verification case to retry.")

        cmd = RetryRDBVerificationCommand(
            document_id=doc_id,
            verification_case_id=uuid.UUID(verification_dto.id),
            actor_id=request.user.id,
        )

        handler = get_official_rdb_verification_handler()
        try:
            dto = handler.retry_verification(cmd)
        except Exception as exc:
            return _error_response(exc)

        return Response(VerificationCaseSerializer(dto).data)


# ── Promotion Views ─────────────────────────────────────────────────


class PromotionRequestView(APIView):
    """Request promotion of verified RDB data.

    POST /api/v1/businesses/{business_id}/verified-rdb-promotion
    """

    permission_classes = [IsAuthenticated]

    def post(self, request, business_id):
        biz_id = _parse_uuid(business_id)
        if biz_id is None:
            return _invalid_uuid_response()

        serializer = PromotionRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        from application.documents.promote_verified_data import (
            PromoteVerifiedRDBDataCommand,
        )

        cmd = PromoteVerifiedRDBDataCommand(
            business_id=biz_id,
            document_id=serializer.validated_data["document_id"],
            verification_evidence_id=serializer.validated_data["verification_evidence_id"],
            actor_id=request.user.id,
        )

        handler = get_promote_verified_rdb_data_handler()
        try:
            dto = handler.promote(cmd)
        except Exception as exc:
            return _error_response(exc)

        return Response(PromotionSerializer(dto).data, status=201)


class PromotionStatusView(APIView):
    """Get promotion status.

    GET /api/v1/businesses/{business_id}/verified-rdb-promotion
    """

    permission_classes = [IsAuthenticated]

    def get(self, request, business_id):
        biz_id = _parse_uuid(business_id)
        if biz_id is None:
            return _invalid_uuid_response()

        # Get evidence_id from query params
        evidence_id_str = request.query_params.get("verification_evidence_id")
        if not evidence_id_str:
            return Response(
                {"error": {"code": "MISSING_PARAMETER", "message": "verification_evidence_id is required."}},
                status=400,
            )

        evidence_id = _parse_uuid(evidence_id_str)
        if evidence_id is None:
            return _invalid_uuid_response()

        from application.documents.promote_verified_data import (
            GetVerifiedPromotionStatusQuery,
        )

        query = GetVerifiedPromotionStatusQuery(
            business_id=biz_id,
            verification_evidence_id=evidence_id,
            actor_id=request.user.id,
        )

        handler = get_promote_verified_rdb_data_handler()
        try:
            dto = handler.get_promotion_status(query)
        except Exception as exc:
            return _error_response(exc)

        if dto is None:
            return _not_found_response("No promotion found.")

        return Response(PromotionSerializer(dto).data)


class ProvenanceView(APIView):
    """Get verification provenance for a business.

    GET /api/v1/businesses/{business_id}/verification-provenance
    """

    permission_classes = [IsAuthenticated]

    def get(self, request, business_id):
        biz_id = _parse_uuid(business_id)
        if biz_id is None:
            return _invalid_uuid_response()

        from application.documents.promote_verified_data import (
            GetBusinessVerificationProvenanceQuery,
        )

        query = GetBusinessVerificationProvenanceQuery(
            business_id=biz_id, actor_id=request.user.id
        )

        handler = get_promote_verified_rdb_data_handler()
        try:
            dto = handler.get_provenance(query)
        except Exception as exc:
            return _error_response(exc)

        return Response(ProvenanceSerializer(dto).data)


# ── Business Status Views ───────────────────────────────────────────


class BusinessStatusVerificationView(APIView):
    """Request business status verification.

    POST /api/v1/businesses/{business_id}/status-verification
    """

    permission_classes = [IsAuthenticated]

    def post(self, request, business_id):
        biz_id = _parse_uuid(business_id)
        if biz_id is None:
            return _invalid_uuid_response()

        from application.vendors.verify_business_status import (
            RequestBusinessStatusVerificationCommand,
        )

        cmd = RequestBusinessStatusVerificationCommand(
            business_id=biz_id,
            actor_id=request.user.id,
        )

        handler = get_status_verification_handler()
        try:
            dto = handler.request_status_verification(cmd)
        except Exception as exc:
            return _error_response(exc)

        return Response(StatusVerificationCaseSerializer(dto).data, status=201)


class BusinessCurrentStatusView(APIView):
    """Get current business status.

    GET /api/v1/businesses/{business_id}/current-status
    """

    permission_classes = [IsAuthenticated]

    def get(self, request, business_id):
        biz_id = _parse_uuid(business_id)
        if biz_id is None:
            return _invalid_uuid_response()

        from application.vendors.verify_business_status import (
            GetBusinessCurrentStatusQuery,
        )

        query = GetBusinessCurrentStatusQuery(
            business_id=biz_id, actor_id=request.user.id
        )

        handler = get_status_verification_handler()
        try:
            dto = handler.get_current_status(query)
        except Exception as exc:
            return _error_response(exc)

        return Response(BusinessCurrentStatusSerializer(dto).data)


class BusinessStatusHistoryView(APIView):
    """Get business status history.

    GET /api/v1/businesses/{business_id}/status-history
    """

    permission_classes = [IsAuthenticated]

    def get(self, request, business_id):
        biz_id = _parse_uuid(business_id)
        if biz_id is None:
            return _invalid_uuid_response()

        # Status history is provided through Application query
        # For now, return empty history — the domain handler will provide this
        return Response({"entries": []})


class BusinessStatusRetryView(APIView):
    """Retry business status verification.

    POST /api/v1/businesses/{business_id}/status-verification/retry
    """

    permission_classes = [IsAuthenticated]

    def post(self, request, business_id):
        biz_id = _parse_uuid(business_id)
        if biz_id is None:
            return _invalid_uuid_response()

        # For now, just re-request status verification
        from application.vendors.verify_business_status import (
            RequestBusinessStatusVerificationCommand,
        )

        cmd = RequestBusinessStatusVerificationCommand(
            business_id=biz_id,
            actor_id=request.user.id,
        )

        handler = get_status_verification_handler()
        try:
            dto = handler.request_status_verification(cmd)
        except Exception as exc:
            return _error_response(exc)

        return Response(StatusVerificationCaseSerializer(dto).data, status=201)


# ── Helper functions ────────────────────────────────────────────────


def _parse_uuid(value) -> uuid.UUID | None:
    """Parse a UUID from a string, returning None on failure."""
    try:
        return uuid.UUID(str(value))
    except (ValueError, TypeError):
        return None


def _invalid_uuid_response() -> Response:
    return Response(
        {"error": {"code": "INVALID_UUID", "message": "Invalid ID format."}},
        status=400,
    )


def _not_found_response(message: str) -> Response:
    return Response(
        {"error": {"code": "NOT_FOUND", "message": message}},
        status=404,
    )


def _not_authorized_response() -> Response:
    return Response(
        {"error": {"code": "FORBIDDEN", "message": "Not authorized to view this resource."}},
        status=403,
    )


def _user_owns_document(user_id: uuid.UUID, document_id: uuid.UUID) -> bool:
    """Check if a user owns a document."""
    from infrastructure.documents.repository import DjangoDocumentRepository

    repo = DjangoDocumentRepository()
    document = repo.get_by_id(document_id)
    if document is None:
        return False
    return document.owner_id == user_id


def _sanitize_filename(filename: str) -> str:
    """Sanitize a filename for Content-Disposition header."""
    import re
    # Remove path separators and control characters
    safe = re.sub(r'[/\\:*?"<>|\x00-\x1f]', '_', filename)
    # Limit length
    if len(safe) > 200:
        safe = safe[:200]
    return safe



