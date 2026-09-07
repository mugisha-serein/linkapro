"""URL routing for Review Case API endpoints."""

from django.urls import path

from .api_views import (
    ReviewCaseApproveView,
    ReviewCaseAssignView,
    ReviewCaseCloseView,
    ReviewCaseCorrectAndApproveView,
    ReviewCaseCreateView,
    ReviewCaseDetailView,
    ReviewCaseEvidenceView,
    ReviewCaseListView,
    ReviewCaseRejectView,
    ReviewCaseStartView,
)

app_name = "review-api-v1"

urlpatterns = [
    path(
        "",
        ReviewCaseListView.as_view(),
        name="review-case-list",
    ),
    path(
        "<uuid:review_case_id>/",
        ReviewCaseDetailView.as_view(),
        name="review-case-detail",
    ),
    path(
        "<uuid:review_case_id>/evidence/",
        ReviewCaseEvidenceView.as_view(),
        name="review-case-evidence",
    ),
    path(
        "<uuid:review_case_id>/assign/",
        ReviewCaseAssignView.as_view(),
        name="review-case-assign",
    ),
    path(
        "<uuid:review_case_id>/start/",
        ReviewCaseStartView.as_view(),
        name="review-case-start",
    ),
    path(
        "<uuid:review_case_id>/approve/",
        ReviewCaseApproveView.as_view(),
        name="review-case-approve",
    ),
    path(
        "<uuid:review_case_id>/correct-and-approve/",
        ReviewCaseCorrectAndApproveView.as_view(),
        name="review-case-correct-and-approve",
    ),
    path(
        "<uuid:review_case_id>/reject/",
        ReviewCaseRejectView.as_view(),
        name="review-case-reject",
    ),
    path(
        "<uuid:review_case_id>/close/",
        ReviewCaseCloseView.as_view(),
        name="review-case-close",
    ),
]
