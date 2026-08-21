"""Vendor portal — lets vendors view events they are assigned to.

Endpoints:
    GET /vendor-portal/events/  — list events where the vendor has vendor_read access
    GET /vendor-portal/events/<event_id>/  — detail of a specific assigned event
"""

from django.conf import settings as django_settings
from rest_framework import status as http_status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from interface.common.permissions import IsVendor
from interface.events.models import Event, EventCollaborator


def _paginate(request, queryset):
    """Offset-based pagination using query params ``page`` and ``page_size``."""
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


class VendorPortalEventListView(APIView):
    """List events where the authenticated vendor has vendor_read access."""

    permission_classes = [IsAuthenticated, IsVendor]

    def get(self, request):
        collaborator_event_ids = EventCollaborator.objects.filter(
            user=request.user,
            role=EventCollaborator.Role.VENDOR_READ,
        ).values_list("event_id", flat=True)

        events = (
            Event.objects.filter(
                id__in=collaborator_event_ids,
                is_deleted=False,
            )
            .select_related("planner")
            .order_by("-created_at")
        )

        paginated = _paginate(request, events)

        data = []
        for event in paginated["results"]:
            data.append(
                {
                    "id": str(event.id),
                    "name": event.name,
                    "event_type": event.event_type,
                    "event_date": event.event_date.isoformat(),
                    "venue": event.venue,
                    "status": event.status,
                    "country": event.country,
                    "currency": event.currency,
                    "created_at": event.created_at.isoformat(),
                }
            )

        return Response(
            {
                "count": paginated["count"],
                "page": paginated["page"],
                "page_size": paginated["page_size"],
                "total_pages": paginated["total_pages"],
                "results": data,
            }
        )


class VendorPortalEventDetailView(APIView):
    """Detail view for a single event the vendor has access to."""

    permission_classes = [IsAuthenticated, IsVendor]

    def get(self, request, event_id):
        # Verify the vendor has access to this event.
        has_access = EventCollaborator.objects.filter(
            event_id=event_id,
            user=request.user,
            role=EventCollaborator.Role.VENDOR_READ,
        ).exists()

        if not has_access:
            return Response(
                {"error": "You do not have access to this event."},
                status=http_status.HTTP_404_NOT_FOUND,
            )

        try:
            event = Event.objects.select_related("planner").get(
                id=event_id, is_deleted=False
            )
        except Event.DoesNotExist:
            return Response(
                {"error": "Not found"},
                status=http_status.HTTP_404_NOT_FOUND,
            )

        return Response(
            {
                "id": str(event.id),
                "name": event.name,
                "event_type": event.event_type,
                "event_date": event.event_date.isoformat(),
                "venue": event.venue,
                "expected_guests": event.expected_guests,
                "total_budget": str(event.total_budget),
                "currency": event.currency,
                "status": event.status,
                "country": event.country,
                "created_at": event.created_at.isoformat(),
                "updated_at": event.updated_at.isoformat(),
                "planner_name": event.planner.first_name or event.planner.email,
            }
        )
