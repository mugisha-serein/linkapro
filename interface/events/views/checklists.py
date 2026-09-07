"""Checklist management views for Events."""
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from application.events.checklists.commands import UpdateChecklistItemCommand
from application.events.shared.authorization import AuthorizationError
from domain.events.checklists.errors import (
    ChecklistCompletedError,
    ChecklistNotDeletable,
    ChecklistNotEditable,
    ChecklistNotFound,
    InvalidChecklistDueDate,
    InvalidChecklistItem,
)
from domain.events.event.errors import (
    EventNotFound,
    InvalidEventDetails,
    UnauthorizedMutation,
)
from interface.common.permissions import IsChecklistItemOwner, IsEventOwner, IsPlanner
from interface.events.response_serializers import (
    serialize_checklist_dto,
    serialize_checklist_item_dto,
)
from interface.events.serializers import (
    AddChecklistItemSerializer,
    CreateChecklistSerializer,
    UpdateChecklistItemSerializer,
)
from ..services import get_command_handlers, get_query_handlers, get_unit_of_work

_NOT_FOUND_RESPONSE = Response({"error": "Not found"}, status=status.HTTP_404_NOT_FOUND)

_CHECKLIST_DOMAIN_ERRORS = (
    InvalidEventDetails,
    EventNotFound,
    UnauthorizedMutation,
    InvalidChecklistItem,
    ChecklistNotFound,
    ChecklistCompletedError,
    ChecklistNotDeletable,
    ChecklistNotEditable,
    InvalidChecklistDueDate,
    AuthorizationError,
)


class ChecklistListCreateView(APIView):
    # READ: any collaborator.  WRITE: owner or co_planner.
    permission_classes = [IsAuthenticated, IsPlanner, IsEventOwner]

    def get(self, request, event_id):
        handlers = get_query_handlers()
        checklists = handlers.list_checklists_by_event(event_id)
        return Response(
            [serialize_checklist_dto(checklist) for checklist in checklists]
        )

    def post(self, request, event_id):
        serializer = CreateChecklistSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            with get_unit_of_work() as uow:
                cmd = serializer.to_command(event_id=event_id, actor_id=request.user.id)
                command_handlers = get_command_handlers()
                checklist = command_handlers.create_checklist(cmd)
                uow.commit()
        except _CHECKLIST_DOMAIN_ERRORS as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(
            serialize_checklist_dto(checklist), status=status.HTTP_201_CREATED
        )


class ChecklistItemListCreateView(APIView):
    permission_classes = [IsAuthenticated, IsPlanner, IsChecklistItemOwner]

    def get(self, request, checklist_id):
        handlers = get_query_handlers()
        checklist = handlers.get_checklist(checklist_id)
        if not checklist:
            return _NOT_FOUND_RESPONSE
        items = handlers.list_checklist_items(checklist_id)
        return Response([serialize_checklist_item_dto(item) for item in items])

    def post(self, request, checklist_id):
        handlers = get_query_handlers()
        checklist = handlers.get_checklist(checklist_id)
        if not checklist:
            return _NOT_FOUND_RESPONSE
        serializer = AddChecklistItemSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            with get_unit_of_work() as uow:
                cmd = serializer.to_command(
                    checklist_id=checklist_id,
                    event_id=checklist.event_id,
                    actor_id=request.user.id,
                )
                command_handlers = get_command_handlers()
                item = command_handlers.add_checklist_item(cmd)
                uow.commit()
        except _CHECKLIST_DOMAIN_ERRORS as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(
            serialize_checklist_item_dto(item), status=status.HTTP_201_CREATED
        )


class ChecklistItemDetailView(APIView):
    permission_classes = [IsAuthenticated, IsPlanner, IsChecklistItemOwner]

    def patch(self, request, item_id):
        handlers = get_query_handlers()
        item = handlers.checklist_item_repo.get_by_id(item_id)
        if not item:
            return _NOT_FOUND_RESPONSE
        serializer = UpdateChecklistItemSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            with get_unit_of_work() as uow:
                cmd = UpdateChecklistItemCommand(
                    item_id=item.id,
                    actor_id=request.user.id,
                    description=serializer.validated_data.get("description"),
                    status=serializer.validated_data.get("status"),
                    due_date=serializer.validated_data.get("due_date"),
                    assigned_to=serializer.validated_data.get("assigned_to"),
                )
                command_handlers = get_command_handlers()
                saved = command_handlers.update_checklist_item(cmd)
                uow.commit()
        except _CHECKLIST_DOMAIN_ERRORS as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(serialize_checklist_item_dto(saved))


class ChecklistDetailView(APIView):
    """PATCH to update checklist details (name, due_date, priority, assigned_to, category).

    Only unfinished (PENDING/OVERDUE) checklists can be edited.
    COMPLETED checklists reject all edits.
    """
    permission_classes = [IsAuthenticated, IsPlanner, IsEventOwner]

    def patch(self, request, event_id, checklist_id):
        from interface.events.serializers import UpdateChecklistSerializer

        serializer = UpdateChecklistSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            with get_unit_of_work() as uow:
                cmd = serializer.to_command(
                    checklist_id=checklist_id,
                    event_id=event_id,
                    actor_id=request.user.id,
                )
                command_handlers = get_command_handlers()
                checklist = command_handlers.update_checklist(cmd)
                uow.commit()
        except _CHECKLIST_DOMAIN_ERRORS as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(serialize_checklist_dto(checklist))


class ChecklistCompleteView(APIView):
    """POST to mark a checklist as completed."""
    permission_classes = [IsAuthenticated, IsPlanner, IsEventOwner]

    def post(self, request, event_id, checklist_id):
        from application.events.checklists.commands import CompleteChecklistCommand
        try:
            with get_unit_of_work() as uow:
                cmd = CompleteChecklistCommand(
                    checklist_id=checklist_id,
                    event_id=event_id,
                    actor_id=request.user.id,
                )
                command_handlers = get_command_handlers()
                checklist = command_handlers.complete_checklist(cmd)
                uow.commit()
        except _CHECKLIST_DOMAIN_ERRORS as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(serialize_checklist_dto(checklist))
