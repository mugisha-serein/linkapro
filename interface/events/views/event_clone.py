"""Event clone view — delegates to CloneEventHandler via WorkspaceGenerationPort."""
import uuid

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from application.events.shared.authorization import AuthorizationError
from interface.common.permissions import IsPlanner
from domain.events.event.errors import (
    EventNotFound,
    InvalidEventDate,
    InvalidEventDetails,
    InvalidStatusTransition,
    UnauthorizedMutation,
)
from interface.events.response_serializers import (
    serialize_event_dto,
)
from interface.events.serializers import CloneEventSerializer
from ..services import get_clone_event_handler, _get_event_repo

_DOMAIN_ERRORS = (
    AuthorizationError,
    InvalidEventDetails,
    EventNotFound,
    UnauthorizedMutation,
    InvalidStatusTransition,
    InvalidEventDate,
)


class EventCloneView(APIView):
    """POST /events/{id}/clone/ — Clone event into new ACTIVE event.

    Delegates to CloneEventHandler which manages its own UoW (atomic).
    Workspace generation is handled inside the handler via the port —
    this view has ZERO workspace/Interface imports.
    """

    permission_classes = [IsAuthenticated, IsPlanner]

    def post(self, request, event_id):
        from application.events.event.clone_handlers import CloneEventFullCommand

        serializer = CloneEventSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        cmd = CloneEventFullCommand(
            event_id=event_id,
            actor_id=request.user.id,
            name=data.get("name"),
            event_date=data.get("event_date"),
        )
        handler = get_clone_event_handler()
        try:
            result = handler.clone_event(cmd)
        except _DOMAIN_ERRORS as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        new_event_id = uuid.UUID(result["id"])
        event_repo = _get_event_repo()
        new_event = event_repo.get_by_id(new_event_id)
        if new_event:
            # New cloned event has zero vendor assignments
            return Response(
                serialize_event_dto(new_event), status=status.HTTP_201_CREATED
            )
        return Response(result, status=status.HTTP_201_CREATED)
