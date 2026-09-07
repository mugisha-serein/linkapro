from django.urls import path

from .document_views import DocumentStatusView, DocumentUploadView
from .views import ExportJobStatusView, ExportRequestView

urlpatterns = [
    path(
        "events/<uuid:event_id>/export/",
        ExportRequestView.as_view(),
        name="request-export",
    ),
    path(
        "jobs/<uuid:job_id>/", ExportJobStatusView.as_view(), name="export-job-status"
    ),
    # New canonical Document endpoints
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
]
