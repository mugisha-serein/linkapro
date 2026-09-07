"""Lifecycle transition views for Events."""
import uuid

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from application.events.event.commands import (
    ArchiveEventCommand,
    CancelEventCommand,
    CompleteEventCommand,
    RestoreEventCommand,
)
from application.events.shared.authorization import AuthorizationError
from domain.events.event.errors import (
    EventNotFound,
    InvalidEventDate,
    InvalidEventDetails,
    InvalidStatusTransition,
    UnauthorizedMutation,
)
from interface.common.permissions import IsEventOwner, IsPlanner
from interface.events.response_serializers import (
    serialize_event_dto,
)
from interface.events.serializers import (
    ArchiveEventSerializer,
    CancelEventSerializer,
    CompleteEventSerializer,
    RestoreEventSerializer,
    TransitionEventStatusSerializer,
)
from ..services import get_command_handlers, get_unit_of_work

_DOMAIN_ERRORS = (
    AuthorizationError,
    InvalidEventDetails,
    EventNotFound,
    UnauthorizedMutation,
    InvalidStatusTransition,
    InvalidEventDate,
)


class _LifecycleEndpointBase(APIView):
    """Base class for dedicated lifecycle action endpoints."""

    permission_classes = [IsAuthenticated, IsPlanner, IsEventOwner]
    serializer_class = None
    handler_method = None

    def post(self, request, event_id):
        serializer = self.serializer_class(data=request.data)
        serializer.is_valid(raise_exception=True)
        cmd = serializer.to_command(event_id=event_id, actor_id=request.user.id)
        command_handlers = get_command_handlers()
        try:
            with get_unit_of_work() as uow:
                result = getattr(command_handlers, self.handler_method)(cmd)
                uow.commit()
        except _DOMAIN_ERRORS as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        if result is None:
            # Delete returns None
            return Response(status=status.HTTP_204_NO_CONTENT)
        # vendor counts are already in the result DTO from the command handler
        return Response(serialize_event_dto(result))


class EventCompleteView(_LifecycleEndpointBase):
    """POST /events/{id}/complete/ — ACTIVE → COMPLETED."""

    serializer_class = CompleteEventSerializer
    handler_method = "complete_event"


class EventCancelView(_LifecycleEndpointBase):
    """POST /events/{id}/cancel/ — ACTIVE → CANCELLED."""

    serializer_class = CancelEventSerializer
    handler_method = "cancel_event"


class EventArchiveView(_LifecycleEndpointBase):
    """POST /events/{id}/archive/ — COMPLETED → ARCHIVED."""

    serializer_class = ArchiveEventSerializer
    handler_method = "archive_event"


class EventRestoreView(_LifecycleEndpointBase):
    """POST /events/{id}/restore/ — deleted ACTIVE → ACTIVE."""

    serializer_class = RestoreEventSerializer
    handler_method = "restore_event"


# -----------------------------------------------------------------------
# Legacy generic status transition (kept for backward compat / bulk-status)
# -----------------------------------------------------------------------


class _EventOwnerOrTransition(IsEventOwner):
    """IsEventOwner with writable check disabled — used by status transition view."""

    enforce_writable = False


class EventStatusTransitionView(APIView):
    """Transition an event's lifecycle status (generic endpoint)."""

    permission_classes = [IsAuthenticated, IsPlanner, _EventOwnerOrTransition]

    def post(self, request, event_id):
        serializer = TransitionEventStatusSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        cmd = serializer.to_command(event_id=event_id, actor_id=request.user.id)
        command_handlers = get_command_handlers()
        try:
            with get_unit_of_work() as uow:
                updated = command_handlers.transition_status(cmd)
                uow.commit()
        except _DOMAIN_ERRORS as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        # vendor counts are already in the updated DTO from the command handler
        return Response(serialize_event_dto(updated))


class EventBulkStatusTransitionView(APIView):
    """Bulk-transition multiple events to the same status."""

    permission_classes = [IsAuthenticated, IsPlanner]

    def post(self, request):
        event_ids = request.data.get("event_ids", [])
        if not event_ids or not isinstance(event_ids, list):
            return Response(
                {"event_ids": ["This field is required and must be a non-empty list."]},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Validate status through the serializer — single source of truth
        # for valid status choices, consistent with the single-event transition.
        status_serializer = TransitionEventStatusSerializer(data=request.data)
        status_serializer.is_valid(raise_exception=True)

        # Load events through the repository — never direct ORM access.
        from infrastructure.events.repos.event.event_repository import EventRepository
        event_repo = EventRepository()
        all_events = event_repo.list_by_planner(request.user.id)
        # Filter to requested IDs and non-deleted events.
        event_id_set = {eid if isinstance(eid, uuid.UUID) else uuid.UUID(eid) for eid in event_ids}
        events = [e for e in all_events if e.id in event_id_set and not e.is_deleted]
        found_ids = {str(e.id) for e in events}
        not_found = [eid for eid in event_ids if eid not in found_ids]

        command_handlers = get_command_handlers()
        results = {"succeeded": [], "failed": []}

        for event in events:
            try:
                with get_unit_of_work() as uow:
                    cmd = status_serializer.to_command(
                        event_id=event.id, actor_id=request.user.id,
                    )
                    command_handlers.transition_status(cmd)
                    uow.commit()
                results["succeeded"].append(str(event.id))
            except _DOMAIN_ERRORS as exc:
                results["failed"].append({"id": str(event.id), "error": str(exc)})
            except Exception as exc:
                results["failed"].append({"id": str(event.id), "error": str(exc)})

        if not_found:
            for eid in not_found:
                results["failed"].append({"id": eid, "error": "Event not found."})

        return Response(results)
