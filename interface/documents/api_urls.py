"""URL routing for the Document Verification Pipeline API.

API Version: v1
Base path: /api/v1/documents/
"""

from django.urls import path

from .api_views import (
    DocumentCandidateView,
    DocumentDownloadView,
    DocumentExtractionView,
    DocumentListView,
    DocumentOCREvidenceView,
    DocumentOCRPagesView,
    DocumentPipelineView,
    DocumentProcessView,
    DocumentStatusView,
    DocumentUploadView,
    DocumentValidationHistoryView,
    DocumentValidationView,
    OfficialVerificationDetailView,
    OfficialVerificationRequestView,
    OfficialVerificationRetryView,
    ReviewCaseCreateView,
)

app_name = "documents-api-v1"

urlpatterns = [
    # ── Documents ───────────────────────────────────────────────────
    path(
        "",
        DocumentListView.as_view(),
        name="document-list",
    ),
    path(
        "upload/",
        DocumentUploadView.as_view(),
        name="document-upload",
    ),
    path(
        "<uuid:document_id>/",
        DocumentStatusView.as_view(),
        name="document-status",
    ),
    path(
        "<uuid:document_id>/process/",
        DocumentProcessView.as_view(),
        name="document-process",
    ),
    path(
        "<uuid:document_id>/pipeline/",
        DocumentPipelineView.as_view(),
        name="document-pipeline",
    ),
    path(
        "<uuid:document_id>/download/",
        DocumentDownloadView.as_view(),
        name="document-download",
    ),
    # ── OCR ─────────────────────────────────────────────────────────
    path(
        "<uuid:document_id>/ocr/",
        DocumentOCREvidenceView.as_view(),
        name="document-ocr",
    ),
    path(
        "<uuid:document_id>/ocr/pages/",
        DocumentOCRPagesView.as_view(),
        name="document-ocr-pages",
    ),
    # ── Extraction ──────────────────────────────────────────────────
    path(
        "<uuid:document_id>/extraction/",
        DocumentExtractionView.as_view(),
        name="document-extraction",
    ),
    path(
        "<uuid:document_id>/candidate/",
        DocumentCandidateView.as_view(),
        name="document-candidate",
    ),
    # ── Validation ──────────────────────────────────────────────────
    path(
        "<uuid:document_id>/validation/",
        DocumentValidationView.as_view(),
        name="document-validation",
    ),
    path(
        "<uuid:document_id>/validation/history/",
        DocumentValidationHistoryView.as_view(),
        name="document-validation-history",
    ),
    # ── Official Verification ───────────────────────────────────────
    path(
        "<uuid:document_id>/official-verification/",
        OfficialVerificationDetailView.as_view(),
        name="document-official-verification",
    ),
    path(
        "<uuid:document_id>/official-verification/request/",
        OfficialVerificationRequestView.as_view(),
        name="document-official-verification-request",
    ),
    path(
        "<uuid:document_id>/official-verification/retry/",
        OfficialVerificationRetryView.as_view(),
        name="document-official-verification-retry",
    ),
    # ── Review (create only — list/detail/actions under review-cases/) ──
    path(
        "<uuid:document_id>/review/",
        ReviewCaseCreateView.as_view(),
        name="document-review-create",
    ),
]
