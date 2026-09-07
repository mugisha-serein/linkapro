"""Guest management views for Events."""
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from application.events.guests.commands import DeleteGuestCommand, UpdateGuestCommand
from domain.events.event.errors import (
    EventNotFound,
    InvalidEventDetails,
    UnauthorizedMutation,
)
from domain.events.guests.errors import GuestNotFound, InvalidGuestEntry
from interface.common.permissions import IsEventOwner, IsGuestOwner, IsPlanner
from interface.events.response_serializers import serialize_guest_dto
from interface.events.serializers import AddGuestSerializer, UpdateGuestSerializer
from ..services import get_command_handlers, get_query_handlers, get_unit_of_work

_NOT_FOUND_RESPONSE = Response({"error": "Not found"}, status=status.HTTP_404_NOT_FOUND)


class GuestListCreateView(APIView):
    # READ: any collaborator.  WRITE: owner or co_planner.
    permission_classes = [IsAuthenticated, IsPlanner, IsEventOwner]

    def get(self, request, event_id):
        handlers = get_query_handlers()
        guests = handlers.list_guests(event_id)
        return Response([serialize_guest_dto(guest) for guest in guests])

    def post(self, request, event_id):
        serializer = AddGuestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            with get_unit_of_work() as uow:
                cmd = serializer.to_command(event_id=event_id, actor_id=request.user.id)
                command_handlers = get_command_handlers()
                guest = command_handlers.add_guest(cmd)
                uow.commit()
        except (
            InvalidEventDetails,
            EventNotFound,
            UnauthorizedMutation,
            InvalidGuestEntry,
            GuestNotFound,
        ) as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(serialize_guest_dto(guest), status=status.HTTP_201_CREATED)


class GuestDetailView(APIView):
    permission_classes = [IsAuthenticated, IsPlanner, IsGuestOwner]

    def _get_guest_repo(self):
        from infrastructure.events.repos.guests.guest_repository import (
            GuestEntryRepository,
        )
        return GuestEntryRepository()

    def patch(self, request, guest_id):
        from domain.events.guests.errors import GuestNotFound
        guest_repo = self._get_guest_repo()
        guest = guest_repo.get_by_id(guest_id)
        if not guest:
            return _NOT_FOUND_RESPONSE
        serializer = UpdateGuestSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        try:
            with get_unit_of_work() as uow:
                data = serializer.validated_data
                cmd = UpdateGuestCommand(
                    guest_id=guest.id,
                    event_id=guest.event_id,
                    actor_id=request.user.id,
                    full_name=data.get("full_name"),
                    email=data.get("email"),
                    phone=data.get("phone"),
                    rsvp_status=data.get("rsvp_status"),
                    dietary_restrictions=data.get("dietary_restrictions"),
                    plus_one=data.get("plus_one"),
                    table_assignment=data.get("table_assignment"),
                    notes=data.get("notes"),
                )
                updated = get_command_handlers().update_guest(cmd)
                uow.commit()
        except (
            InvalidEventDetails,
            EventNotFound,
            UnauthorizedMutation,
            InvalidGuestEntry,
            GuestNotFound,
        ) as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(serialize_guest_dto(updated))

    def delete(self, request, guest_id):
        from domain.events.guests.errors import GuestNotFound
        guest_repo = self._get_guest_repo()
        guest = guest_repo.get_by_id(guest_id)
        if not guest:
            return _NOT_FOUND_RESPONSE
        try:
            with get_unit_of_work() as uow:
                cmd = DeleteGuestCommand(guest_id=guest.id, event_id=guest.event_id, actor_id=request.user.id)
                get_command_handlers().delete_guest(cmd)
                uow.commit()
        except (
            InvalidEventDetails,
            EventNotFound,
            UnauthorizedMutation,
            InvalidGuestEntry,
            GuestNotFound,
        ) as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(status=status.HTTP_204_NO_CONTENT)
