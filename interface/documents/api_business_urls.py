"""URL routing for Business Promotion and Status API endpoints."""

from django.urls import path

from .api_views import (
    BusinessCurrentStatusView,
    BusinessStatusHistoryView,
    BusinessStatusRetryView,
    BusinessStatusVerificationView,
    PromotionRequestView,
    PromotionStatusView,
    ProvenanceView,
)

app_name = "business-api-v1"

urlpatterns = [
    # ── Promotion ───────────────────────────────────────────────────
    path(
        "<uuid:business_id>/verified-rdb-promotion/",
        PromotionStatusView.as_view(),
        name="business-promotion-status",
    ),
    path(
        "<uuid:business_id>/verified-rdb-promotion/request/",
        PromotionRequestView.as_view(),
        name="business-promotion-request",
    ),
    path(
        "<uuid:business_id>/verification-provenance/",
        ProvenanceView.as_view(),
        name="business-provenance",
    ),
    # ── Business Status ─────────────────────────────────────────────
    path(
        "<uuid:business_id>/status-verification/",
        BusinessStatusVerificationView.as_view(),
        name="business-status-verification",
    ),
    path(
        "<uuid:business_id>/status-verification/retry/",
        BusinessStatusRetryView.as_view(),
        name="business-status-retry",
    ),
    path(
        "<uuid:business_id>/current-status/",
        BusinessCurrentStatusView.as_view(),
        name="business-current-status",
    ),
    path(
        "<uuid:business_id>/status-history/",
        BusinessStatusHistoryView.as_view(),
        name="business-status-history",
    ),
]
