from django.contrib import admin
from django.urls import include, path

from interface.documents.views import ExportJobStatusView, ExportRequestView

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/django/identity/", include("interface.identity.urls")),
    path(
        "api/django/events/<uuid:event_id>/export/",
        ExportRequestView.as_view(),
        name="event-export-alias",
    ),
    path(
        "api/django/exports/<uuid:job_id>/",
        ExportJobStatusView.as_view(),
        name="export-job-status-alias",
    ),
    path("api/django/events/", include("interface.events.urls")),
    path("api/django/vendors/", include("interface.vendors.urls")),
    path("api/django/documents/", include("interface.documents.urls")),
    path("api/django/governance/", include("interface.governance.urls")),
    # ── Document Verification Pipeline API v1 ──────────────────────
    path("api/v1/documents/", include("interface.documents.api_urls")),
    path("api/v1/review-cases/", include("interface.documents.api_review_urls")),
    path("api/v1/businesses/", include("interface.documents.api_business_urls")),
]
