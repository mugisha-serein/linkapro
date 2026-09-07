"""Core event CRUD views — list, create, detail, update, delete."""
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from django.core.exceptions import ImproperlyConfigured
from application.events.event.commands import DeleteEventCommand
from domain.events.event.errors import (
    EventNotFound,
    InvalidEventDate,
    InvalidEventDetails,
    InvalidStatusTransition,
    UnauthorizedMutation,
)
from application.events.shared.authorization import AuthorizationError
from interface.common.api_responses import api_error
from interface.common.permissions import IsEventOwner, IsPlanner
from interface.events.response_serializers import (
    serialize_event_dto,
)
from interface.events.serializers import (
    CreateEventSerializer,
    UpdateEventSerializer,
)
from interface.events.throttles import EventCreateThrottle
from interface.events.views.base import PlannerWorkspaceView

from ..services import (
    get_command_handlers,
    get_query_handlers,
    get_unit_of_work,
)

_NOT_FOUND_RESPONSE = Response({"error": "Not found"}, status=status.HTTP_404_NOT_FOUND)

_DOMAIN_ERRORS = (
    AuthorizationError,
    InvalidEventDetails,
    EventNotFound,
    UnauthorizedMutation,
    InvalidStatusTransition,
    InvalidEventDate,
)


class EventListCreateView(APIView):
    permission_classes = [IsAuthenticated, IsPlanner]
    throttle_classes = [EventCreateThrottle]

    def get(self, request):
        handlers = get_query_handlers()
        events = handlers.list_my_events(actor_id=request.user.id)
        status_filter = request.query_params.get("status")
        if status_filter:
            allowed = {s[0] for s in EventListCreateView._get_status_choices()}
            requested = [s.strip() for s in status_filter.split(",")]
            invalid = set(requested) - allowed
            if invalid:
                return Response(
                    {
                        "status": f"Invalid status filter: {', '.join(invalid)}. "
                        f"Allowed: {', '.join(sorted(allowed))}"
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )
            events = [e for e in events if e.status in requested]
        # vendor counts are now populated by the Application query handler
        return Response([serialize_event_dto(e) for e in events])

    @staticmethod
    def _get_status_choices():
        """Import-free way to get Event status choices."""
        from ..models import Event
        return Event.Status.choices

    def post(self, request):
        serializer = CreateEventSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            with get_unit_of_work() as uow:
                cmd = serializer.to_command(actor_id=request.user.id)
                handlers = get_command_handlers()
                event_dto = handlers.create_event(cmd)
                # Generate workspace inside the transaction so that
                # ImproperlyConfigured failures roll back the event.
                from ..services import _get_workspace_generator
                workspace_gen = _get_workspace_generator()
                workspace_gen.generate_for_event(event_dto.id)
                uow.commit()
        except ImproperlyConfigured as exc:
            return api_error(
                code="rwanda_wedding_template_missing",
                message="We could not prepare your wedding workspace. Please try again or contact support.",
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
                extra={"detail": str(exc)},
                request=request,
            )
        except _DOMAIN_ERRORS as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        # New events have zero vendor assignments
        return Response(
            serialize_event_dto(event_dto), status=status.HTTP_201_CREATED
        )


class EventDetailView(APIView):
    # READ: any collaborator can view.  WRITE: owner or co_planner only.
    permission_classes = [IsAuthenticated, IsPlanner, IsEventOwner]

    def get(self, request, event_id):
        handlers = get_query_handlers()
        event_dto = handlers.get_event(event_id, actor_id=request.user.id)
        return Response(serialize_event_dto(event_dto))

    def patch(self, request, event_id):
        from rest_framework import serializers as drf_serializers

        serializer = UpdateEventSerializer(data=request.data, partial=True)
        try:
            serializer.is_valid(raise_exception=True)
        except drf_serializers.ValidationError as exc:
            # Return serializer field errors in a consistent format
            # that the frontend can parse for both message and field errors.
            return api_error(
                code="validation_error",
                message="Please correct the highlighted fields and try again.",
                field_errors=exc.detail if isinstance(exc.detail, dict) else
                    {"non_field_errors": [str(exc.detail)]},
                status=status.HTTP_400_BAD_REQUEST,
                request=request,
            )
        try:
            with get_unit_of_work() as uow:
                cmd = serializer.to_command(event_id=event_id, actor_id=request.user.id)
                command_handlers = get_command_handlers()
                updated = command_handlers.update_event(cmd)
                uow.commit()
        except _DOMAIN_ERRORS as exc:
            return api_error(
                code="validation_error",
                message=str(exc),
                status=status.HTTP_400_BAD_REQUEST,
                request=request,
            )
        # vendor counts are already in the updated DTO from the command handler
        return Response(serialize_event_dto(updated))

    def delete(self, request, event_id):
        try:
            with get_unit_of_work() as uow:
                command_handlers = get_command_handlers()
                command_handlers.delete_event(
                    DeleteEventCommand(event_id=event_id, actor_id=request.user.id)
                )
                uow.commit()
        except _DOMAIN_ERRORS as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(status=status.HTTP_204_NO_CONTENT)
