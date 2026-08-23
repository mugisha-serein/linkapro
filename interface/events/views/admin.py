"""Admin-only views for managing event types.

All endpoints require admin role. Regular planners can only read active
event types (via the public list endpoint).
"""

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from interface.common.permissions import IsAdmin
from interface.events.models import EventTypeConfig
from interface.events.serializers import (
    CreateEventTypeConfigSerializer,
    EventTypeConfigSerializer,
    UpdateEventTypeConfigSerializer,
)


class EventTypeConfigListView(APIView):
    """List all event types (public, read-only) and create new ones (admin only)."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        """Return all active event types. Available to any authenticated user."""
        types = EventTypeConfig.objects.filter(is_active=True).order_by("code")
        return Response(EventTypeConfigSerializer(types, many=True).data)

    def post(self, request):
        """Create a new event type. Admin only."""
        if request.user.role != "admin":
            return Response(
                {"error": "Admin access required."},
                status=status.HTTP_403_FORBIDDEN,
            )
        serializer = CreateEventTypeConfigSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        event_type = serializer.save()
        return Response(
            EventTypeConfigSerializer(event_type).data,
            status=status.HTTP_201_CREATED,
        )


class EventTypeConfigDetailView(APIView):
    """Retrieve, update, or delete an event type. Admin only."""

    permission_classes = [IsAuthenticated, IsAdmin]

    def get(self, request, type_id):
        try:
            event_type = EventTypeConfig.objects.get(id=type_id)
        except EventTypeConfig.DoesNotExist:
            return Response({"error": "Not found"}, status=status.HTTP_404_NOT_FOUND)
        return Response(EventTypeConfigSerializer(event_type).data)

    def patch(self, request, type_id):
        try:
            event_type = EventTypeConfig.objects.get(id=type_id)
        except EventTypeConfig.DoesNotExist:
            return Response({"error": "Not found"}, status=status.HTTP_404_NOT_FOUND)
        serializer = UpdateEventTypeConfigSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        for field, value in serializer.validated_data.items():
            setattr(event_type, field, value)
        event_type.save()
        return Response(EventTypeConfigSerializer(event_type).data)

    def delete(self, request, type_id):
        """Soft-delete: deactivate the event type instead of removing it."""
        try:
            event_type = EventTypeConfig.objects.get(id=type_id)
        except EventTypeConfig.DoesNotExist:
            return Response({"error": "Not found"}, status=status.HTTP_404_NOT_FOUND)
        # Check if any events are using this type
        from interface.events.models import Event

        in_use = Event.objects.filter(
            event_type=event_type.code, is_deleted=False
        ).exists()
        if in_use:
            return Response(
                {
                    "error": (
                        f"Cannot deactivate '{event_type.label}' — "
                        "it is still in use by active events. "
                        "Deactivate it instead or migrate events to another type first."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        event_type.is_active = False
        event_type.save(update_fields=["is_active", "updated_at"])
        return Response(status=status.HTTP_204_NO_CONTENT)


class EventTypeConfigAdminListView(APIView):
    """Admin-only: list ALL event types (including inactive) for management."""

    permission_classes = [IsAuthenticated, IsAdmin]

    def get(self, request):
        types = EventTypeConfig.objects.all().order_by("code")
        return Response(EventTypeConfigSerializer(types, many=True).data)
