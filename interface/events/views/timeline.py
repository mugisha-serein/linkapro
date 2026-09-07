"""Timeline management views for Events."""
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from application.events.shared.authorization import AuthorizationError
from domain.events.event.errors import (
    EventNotFound,
    InvalidEventDetails,
    UnauthorizedMutation,
)
from domain.events.timeline.errors import InvalidTimelineRange, TimelineBlockNotFound
from interface.common.permissions import IsEventOwner, IsPlanner, IsTimelineBlockOwner
from interface.events.response_serializers import serialize_timeline_block_dto
from interface.events.serializers import (
    AddTimelineBlockSerializer,
    UpdateTimelineBlockSerializer,
)
from ..models import TimelineBlock
from ..services import get_command_handlers, get_query_handlers, get_unit_of_work

_NOT_FOUND_RESPONSE = Response({"error": "Not found"}, status=status.HTTP_404_NOT_FOUND)


class TimelineBlockListCreateView(APIView):
    # READ: any collaborator.  WRITE: owner or co_planner.
    permission_classes = [IsAuthenticated, IsPlanner, IsEventOwner]

    def get(self, request, event_id):
        handlers = get_query_handlers()
        blocks = handlers.list_timeline_blocks(event_id)
        return Response([serialize_timeline_block_dto(block) for block in blocks])

    def post(self, request, event_id):
        serializer = AddTimelineBlockSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            with get_unit_of_work() as uow:
                cmd = serializer.to_command(event_id=event_id, actor_id=request.user.id)
                command_handlers = get_command_handlers()
                block = command_handlers.add_timeline_block(cmd)
                uow.commit()
        except (
            AuthorizationError,
            InvalidEventDetails,
            EventNotFound,
            UnauthorizedMutation,
            InvalidTimelineRange,
            TimelineBlockNotFound,
        ) as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(
            serialize_timeline_block_dto(block), status=status.HTTP_201_CREATED
        )


class TimelineBlockDetailView(APIView):
    permission_classes = [IsAuthenticated, IsPlanner, IsTimelineBlockOwner]

    def patch(self, request, block_id):
        block = TimelineBlock.objects.filter(id=block_id).first()
        if not block:
            return _NOT_FOUND_RESPONSE
        serializer = UpdateTimelineBlockSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            with get_unit_of_work() as uow:
                from application.events.timeline.commands import (
                    UpdateTimelineBlockCommand,
                )

                cmd = UpdateTimelineBlockCommand(
                    block_id=block.id,
                    event_id=block.event_id,
                    title=serializer.validated_data.get("title"),
                    start_time=serializer.validated_data.get("start_time"),
                    end_time=serializer.validated_data.get("end_time"),
                    description=serializer.validated_data.get("description"),
                    location=serializer.validated_data.get("location"),
                    order=serializer.validated_data.get("order"),
                )
                command_handlers = get_command_handlers()
                updated = command_handlers.update_timeline_block(cmd)
                uow.commit()
        except (
            AuthorizationError,
            InvalidEventDetails,
            EventNotFound,
            UnauthorizedMutation,
            InvalidTimelineRange,
            TimelineBlockNotFound,
        ) as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(serialize_timeline_block_dto(updated))
