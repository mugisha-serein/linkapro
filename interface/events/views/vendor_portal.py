"""Vendor portal — lets vendors view events they are assigned to."""

from rest_framework import status as http_status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from interface.common.permissions import IsVendor
from interface.events.models import Event, EventCollaborator

from .base import paginate


class VendorPortalEventListView(APIView):
    permission_classes = [IsAuthenticated, IsVendor]

    def get(self, request):
        collaborator_event_ids = EventCollaborator.objects.filter(
            user=request.user,
            role=EventCollaborator.Role.VENDOR_READ,
        ).values_list("event_id", flat=True)

        events = (
            Event.objects.filter(id__in=collaborator_event_ids, is_deleted=False)
            .select_related("planner")
            .order_by("-created_at")
        )

        paginated = paginate(request, events)
        data = [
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
            for event in paginated["results"]
        ]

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
    permission_classes = [IsAuthenticated, IsVendor]

    def get(self, request, event_id):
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
                {"error": "Not found"}, status=http_status.HTTP_404_NOT_FOUND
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
