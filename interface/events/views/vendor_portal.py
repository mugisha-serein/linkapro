"""Vendor portal — lets vendors view events they are assigned to.

Vendor access is STRICTLY READ-ONLY.  Vendors may only:
• list events they are assigned to (vendor-safe fields only)
• view event basic details (name, type, date, venue, guests)
• view vendor-visible timeline blocks (dates, times, scheduling)

Vendor must NOT see: budget, guests, checklists, workspace,
collaborators, invitations, or be able to mutate anything.

Application layer:
  Vendor portal views delegate to CollaborationQueryHandlers for
  vendor-safe queries.  The application layer is authoritative for
  authorization and data shaping.  The view layer only handles
  HTTP concerns (pagination, serialization, status codes).
"""

from rest_framework import status as http_status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from interface.common.permissions import IsVendor
from interface.events.models import Event, EventCollaborator
from interface.events.services import get_collaboration_query_handlers

from .base import paginate


class VendorPortalEventListView(APIView):
    permission_classes = [IsAuthenticated, IsVendor]

    def get(self, request):
        # Only ACTIVE collaborations grant access.
        # Accept both new "vendor" and legacy "vendor_read" role values.
        collaborator_event_ids = EventCollaborator.objects.filter(
            user=request.user,
            role__in=[EventCollaborator.Role.VENDOR, "vendor_read"],
            is_active=True,
        ).values_list("event_id", flat=True)

        events = (
            Event.objects.filter(id__in=collaborator_event_ids, is_deleted=False)
            .select_related("planner")
            .order_by("-created_at")
        )

        paginated = paginate(request, events)

        # Use vendor-safe mapper for each event.
        from application.events.collaboration.mappers import to_vendor_event_dto

        data = [
            {
                "id": str(dto.id),
                "name": dto.name,
                "event_type": dto.event_type,
                "event_date": dto.event_date.isoformat(),
                "venue": dto.venue,
                "status": dto.status,
                "country": dto.country,
                "currency": dto.currency,
            }
            for dto in (to_vendor_event_dto(e) for e in paginated["results"])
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


# ------------------------------------------------------------------
# Helpers
# ------------------------------------------------------------------


def _vendor_has_access(event_id, user):
    """Return True if *user* is an active vendor collaborator on *event_id*."""
    return EventCollaborator.objects.filter(
        event_id=event_id,
        user=user,
        role__in=[EventCollaborator.Role.VENDOR, "vendor_read"],
        is_active=True,
    ).exists()


def _get_vendor_safe_event(event_id):
    """Fetch a non-deleted event or return None."""
    try:
        return Event.objects.get(id=event_id, is_deleted=False)
    except Event.DoesNotExist:
        return None


# ------------------------------------------------------------------
# Event views (read-only)
# ------------------------------------------------------------------


class VendorPortalEventDetailView(APIView):
    """GET event basic details — vendor-safe fields ONLY.

    Uses the application layer (CollaborationQueryHandlers) for
    authorization and data shaping.  The view only handles HTTP concerns.

    Exposed fields (via VendorEventDTO):
      name, event_type, event_date, venue, expected_guests,
      status, country, currency.

    Deliberately omitted (MUST NOT expose to vendors):
      total_budget, planner_id, planner_name, is_deleted,
      template_version, deleted_at, any internal metadata.
    """

    permission_classes = [IsAuthenticated, IsVendor]

    def get(self, request, event_id):
        handlers = get_collaboration_query_handlers()
        dto = handlers.get_vendor_visible_event(event_id, request.user.id)
        if dto is None:
            return Response(
                {"error": "You do not have access to this event."},
                status=http_status.HTTP_404_NOT_FOUND,
            )

        # Vendor-safe DTO — no budget, no planner identity, no internals.
        return Response(
            {
                "id": str(dto.id),
                "name": dto.name,
                "event_type": dto.event_type,
                "event_date": dto.event_date.isoformat(),
                "venue": dto.venue,
                "expected_guests": dto.expected_guests,
                "status": dto.status,
                "country": dto.country,
                "currency": dto.currency,
            }
        )

    # Block all write methods — vendors are strictly read-only.
    def post(self, request, *args, **kwargs):
        return self._method_not_allowed()

    def put(self, request, *args, **kwargs):
        return self._method_not_allowed()

    def patch(self, request, *args, **kwargs):
        return self._method_not_allowed()

    def delete(self, request, *args, **kwargs):
        return self._method_not_allowed()

    @staticmethod
    def _method_not_allowed():
        return Response(
            {"error": "Vendors have read-only access."},
            status=http_status.HTTP_405_METHOD_NOT_ALLOWED,
        )


# ------------------------------------------------------------------
# Timeline (read-only)
# ------------------------------------------------------------------
# Timeline (read-only)
# ------------------------------------------------------------------


class VendorPortalEventTimelineView(APIView):
    """GET vendor-visible timeline blocks for an event.

    Uses the application layer (CollaborationQueryHandlers) for
    authorization and data shaping.  The view only handles HTTP concerns.

    Exposed fields per block (via VendorTimelineBlockDTO):
      title, start_time, end_time, description, location, order.

    Deliberately omitted:
      event_id (inferred from URL), internal timestamps,
      any planner-only metadata.
    """

    permission_classes = [IsAuthenticated, IsVendor]

    def get(self, request, event_id):
        handlers = get_collaboration_query_handlers()
        dtos = handlers.get_vendor_visible_timeline(event_id, request.user.id)
        if not dtos:
            # Distinguish 404 (no access / event not found) from empty timeline.
            # If vendor has no active collaboration on this event, return 404.
            from interface.events.models import Event, EventCollaborator

            has_access = EventCollaborator.objects.filter(
                event_id=event_id,
                user=request.user,
                role__in=[EventCollaborator.Role.VENDOR, "vendor_read"],
                is_active=True,
            ).exists()
            if not has_access:
                return Response(
                    {"error": "Not found"},
                    status=http_status.HTTP_404_NOT_FOUND,
                )
            return Response([])

        data = [
            {
                "id": str(dto.id),
                "title": dto.title,
                "start_time": dto.start_time.isoformat(),
                "end_time": dto.end_time.isoformat(),
                "description": dto.description,
                "location": dto.location,
                "order": dto.order,
            }
            for dto in dtos
        ]

        return Response(data)

    # Block all write methods — vendors are strictly read-only.
    def post(self, request, *args, **kwargs):
        return self._method_not_allowed()

    def put(self, request, *args, **kwargs):
        return self._method_not_allowed()

    def patch(self, request, *args, **kwargs):
        return self._method_not_allowed()

    def delete(self, request, *args, **kwargs):
        return self._method_not_allowed()

    @staticmethod
    def _method_not_allowed():
        return Response(
            {"error": "Vendors have read-only access."},
            status=http_status.HTTP_405_METHOD_NOT_ALLOWED,
        )
