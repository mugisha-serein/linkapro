"""Views for managing guest RSVP invitations and reminders.

All mutations route through InvitationCommandHandlers — the application
layer is the single entry point for business operations.
"""

from __future__ import annotations

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from application.events.invitation.command_handlers import InvitationCommandHandlers
from application.events.invitation.commands import (
    RecordRsvpCommand,
    SendBulkInvitationsCommand,
    SendBulkRemindersCommand,
    SendInvitationCommand,
    SendReminderCommand,
)
from application.events.shared.authorization import AuthorizationError
from domain.events.invitation.errors import (
    InvitationAlreadySent,
    InvitationNotSent,
    InvalidRsvpToken,
    MaxRemindersReached,
    ReminderCooldownNotMet,
)
from interface.common.permissions import IsEventOwner, IsPlanner
from interface.events.services import (
    get_invitation_command_handlers,
    get_invitation_query_handlers,
    get_unit_of_work,
)


class GuestSendInvitationView(APIView):
    permission_classes = [IsAuthenticated, IsPlanner, IsEventOwner]

    def post(self, request, event_id, guest_id):
        event = getattr(request, "event", None)
        if not event:
            return Response({"error": "Not found"}, status=status.HTTP_404_NOT_FOUND)

        try:
            with get_unit_of_work() as uow:
                cmd = SendInvitationCommand(
                    event_id=event.id,
                    actor_id=request.user.id,
                    guest_id=guest_id,
                )
                handlers = get_invitation_command_handlers()
                result = handlers.send_invitation(cmd)
                uow.commit()
        except AuthorizationError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_403_FORBIDDEN)
        except ValueError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except InvitationAlreadySent as exc:
            return Response({"error": str(exc)}, status=status.HTTP_409_CONFLICT)

        return Response(
            {
                "id": str(result.id),
                "status": result.status,
                "sent_at": result.sent_at.isoformat() if result.sent_at else None,
                "rsvp_token": result.rsvp_token,
            },
            status=status.HTTP_200_OK,
        )


class GuestSendBulkInvitationsView(APIView):
    permission_classes = [IsAuthenticated, IsPlanner, IsEventOwner]

    def post(self, request, event_id):
        event = getattr(request, "event", None)
        if not event:
            return Response({"error": "Not found"}, status=status.HTTP_404_NOT_FOUND)

        try:
            with get_unit_of_work() as uow:
                cmd = SendBulkInvitationsCommand(
                    event_id=event.id,
                    actor_id=request.user.id,
                )
                handlers = get_invitation_command_handlers()
                results = handlers.send_bulk_invitations(cmd)
                uow.commit()
        except AuthorizationError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_403_FORBIDDEN)

        return Response(results, status=status.HTTP_200_OK)


class GuestSendReminderView(APIView):
    permission_classes = [IsAuthenticated, IsPlanner, IsEventOwner]

    def post(self, request, event_id, guest_id):
        event = getattr(request, "event", None)
        if not event:
            return Response({"error": "Not found"}, status=status.HTTP_404_NOT_FOUND)

        try:
            with get_unit_of_work() as uow:
                cmd = SendReminderCommand(
                    event_id=event.id,
                    actor_id=request.user.id,
                    guest_id=guest_id,
                )
                handlers = get_invitation_command_handlers()
                result = handlers.send_reminder(cmd)
                uow.commit()
        except AuthorizationError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_403_FORBIDDEN)
        except MaxRemindersReached as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except ReminderCooldownNotMet as exc:
            return Response({"error": str(exc)}, status=status.HTTP_429_TOO_MANY_REQUESTS)
        except ValueError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        return Response(
            {
                "id": str(result.id),
                "status": result.status,
                "reminder_count": result.reminder_count,
                "last_reminder_at": result.last_reminder_at.isoformat()
                if result.last_reminder_at
                else None,
            },
            status=status.HTTP_200_OK,
        )


class GuestSendBulkRemindersView(APIView):
    permission_classes = [IsAuthenticated, IsPlanner, IsEventOwner]

    def post(self, request, event_id):
        event = getattr(request, "event", None)
        if not event:
            return Response({"error": "Not found"}, status=status.HTTP_404_NOT_FOUND)

        try:
            with get_unit_of_work() as uow:
                cmd = SendBulkRemindersCommand(
                    event_id=event.id,
                    actor_id=request.user.id,
                )
                handlers = get_invitation_command_handlers()
                results = handlers.send_bulk_reminders(cmd)
                uow.commit()
        except AuthorizationError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_403_FORBIDDEN)

        return Response(results, status=status.HTTP_200_OK)


class GuestRsvpSummaryView(APIView):
    permission_classes = [IsAuthenticated, IsPlanner, IsEventOwner]

    def get(self, request, event_id):
        event = getattr(request, "event", None)
        if not event:
            return Response({"error": "Not found"}, status=status.HTTP_404_NOT_FOUND)

        try:
            handlers = get_invitation_query_handlers()
            summary = handlers.get_rsvp_summary(
                event.id, actor_id=request.user.id
            )
        except AuthorizationError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_403_FORBIDDEN)

        return Response(
            {
                "total_guests": summary.total_guests,
                "accepted": summary.accepted,
                "declined": summary.declined,
                "maybe": summary.maybe,
                "pending": summary.pending,
                "response_rate": summary.response_rate,
                "invitations_sent": summary.invitations_sent,
                "reminders_sent": summary.reminders_sent,
            },
            status=status.HTTP_200_OK,
        )


class GuestInvitationStatusView(APIView):
    permission_classes = [IsAuthenticated, IsPlanner, IsEventOwner]

    def get(self, request, event_id, guest_id):
        event = getattr(request, "event", None)
        if not event:
            return Response({"error": "Not found"}, status=status.HTTP_404_NOT_FOUND)

        try:
            handlers = get_invitation_query_handlers()
            dto = handlers.get_invitation_status(
                event.id, guest_id, actor_id=request.user.id
            )
        except AuthorizationError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_403_FORBIDDEN)

        if not dto:
            return Response(
                {"status": "not_sent", "reminder_count": 0},
                status=status.HTTP_200_OK,
            )

        return Response(
            {
                "id": str(dto.id),
                "status": dto.status,
                "sent_at": dto.sent_at.isoformat() if dto.sent_at else None,
                "last_reminder_at": dto.last_reminder_at.isoformat()
                if dto.last_reminder_at
                else None,
                "reminder_count": dto.reminder_count,
                "max_reminders": dto.max_reminders,
                "opened_at": dto.opened_at.isoformat() if dto.opened_at else None,
            },
            status=status.HTTP_200_OK,
        )
