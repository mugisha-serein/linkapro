"""Shared base classes and utilities for event views."""

from django.conf import settings as django_settings
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from interface.common.permissions import IsEventOwner, IsPlanner


class PlannerWorkspaceView(APIView):
    """Base view for workspace endpoints that require planner + event ownership."""

    permission_classes = [IsAuthenticated, IsPlanner, IsEventOwner]

    def get_event(self, request, event_id):
        """Return the event set by IsEventOwner permission on request.event."""
        return getattr(request, "event", None)

    def not_found(self):
        return Response({"error": "Not found"}, status=status.HTTP_404_NOT_FOUND)


def paginated_response(request, queryset, serializer_class):
    """Offset-based pagination returning a DRF Response."""
    default = getattr(django_settings, "WORKSPACE_PAGE_SIZE_DEFAULT", 50)
    min_size = getattr(django_settings, "WORKSPACE_PAGE_SIZE_MIN", 1)
    max_size = getattr(django_settings, "WORKSPACE_PAGE_SIZE_MAX", 100)
    try:
        page = max(int(request.query_params.get("page", 1)), 1)
        page_size = min(
            max(int(request.query_params.get("page_size", default)), min_size),
            max_size,
        )
    except (TypeError, ValueError):
        page, page_size = 1, default
    count = queryset.count()
    start = (page - 1) * page_size
    return Response(
        {
            "count": count,
            "page": page,
            "page_size": page_size,
            "total_pages": max(-(-count // page_size), 1) if count else 1,
            "results": serializer_class(
                queryset[start : start + page_size], many=True
            ).data,
        }
    )


def paginate(request, queryset):
    """Offset-based pagination returning a dict (for vendor portal)."""
    page_size_default = getattr(django_settings, "WORKSPACE_PAGE_SIZE_DEFAULT", 50)
    page_size_min = getattr(django_settings, "WORKSPACE_PAGE_SIZE_MIN", 1)
    page_size_max = getattr(django_settings, "WORKSPACE_PAGE_SIZE_MAX", 100)

    try:
        page = max(int(request.query_params.get("page", 1)), 1)
    except (TypeError, ValueError):
        page = 1
    try:
        page_size = min(
            max(
                int(request.query_params.get("page_size", page_size_default)),
                page_size_min,
            ),
            page_size_max,
        )
    except (TypeError, ValueError):
        page_size = page_size_default

    total = queryset.count()
    start = (page - 1) * page_size
    items = list(queryset[start : start + page_size])
    return {
        "count": total,
        "page": page,
        "page_size": page_size,
        "total_pages": max(-(-total // page_size), 1) if total else 1,
        "results": items,
    }
