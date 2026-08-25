"""Views for managing event collaborators.

All mutations route through CollaborationCommandHandlers — the application
layer is the single entry point for business operations.
"""

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from application.events.collaboration.commands import (
    ChangeCollaboratorRoleCommand,
    InviteCollaboratorCommand,
    ReactivateCollaboratorCommand,
    RemoveCollaboratorCommand,
)
from application.events.shared.authorization import AuthorizationError
from domain.events.collaboration.errors import (
    CannotInviteSelf,
    CollaboratorAlreadyExists,
    CollaboratorNotFound,
)
from interface.common.permissions import IsEventOwner, IsPlanner
from interface.events.models import EventCollaborator
from interface.events.services import (
    get_collaboration_command_handlers,
    get_unit_of_work,
)

from ..collaborator_serializers import (
    EventCollaboratorSerializer,
    InviteCollaboratorSerializer,
)


class EventCollaboratorListView(APIView):
    permission_classes = [IsAuthenticated, IsPlanner, IsEventOwner]

    def get(self, request, event_id):
        event = getattr(request, "event", None)
        if not event:
            return Response({"error": "Not found"}, status=status.HTTP_404_NOT_FOUND)
        collaborators = EventCollaborator.objects.filter(
            event=event, is_active=True
        ).select_related("user", "invited_by", "vendor_profile")
        return Response(EventCollaboratorSerializer(collaborators, many=True).data)

    def post(self, request, event_id):
        event = getattr(request, "event", None)
        if not event:
            return Response({"error": "Not found"}, status=status.HTTP_404_NOT_FOUND)

        serializer = InviteCollaboratorSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        # Look up invitee by email
        from interface.identity.models import User

        try:
            invitee = User.objects.get(email=data["email"])
        except User.DoesNotExist:
            return Response(
                {"email": ["No user found with this email address."]},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            with get_unit_of_work() as uow:
                handlers = get_collaboration_command_handlers()
                cmd = InviteCollaboratorCommand(
                    event_id=event.id,
                    actor_id=request.user.id,
                    invitee_id=invitee.id,
                    role=data["role"],
                    vendor_profile_id=data.get("vendor_profile_id"),
                )
                result = handlers.invite_collaborator(cmd)
                uow.commit()
        except AuthorizationError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_403_FORBIDDEN)
        except CollaboratorAlreadyExists as exc:
            return Response(
                {"error": str(exc)}, status=status.HTTP_409_CONFLICT
            )
        except CannotInviteSelf as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except ValueError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        return Response(
            {
                "id": str(result.id),
                "event_id": str(result.event_id),
                "user_id": str(result.user_id),
                "role": result.role,
                "is_active": result.is_active,
            },
            status=status.HTTP_201_CREATED,
        )


class EventCollaboratorDetailView(APIView):
    permission_classes = [IsAuthenticated, IsPlanner, IsEventOwner]

    def patch(self, request, event_id, collaborator_id):
        event = getattr(request, "event", None)
        if not event:
            return Response({"error": "Not found"}, status=status.HTTP_404_NOT_FOUND)

        new_role = request.data.get("role")
        if not new_role:
            return Response(
                {"error": "role is required."}, status=status.HTTP_400_BAD_REQUEST
            )

        try:
            with get_unit_of_work() as uow:
                handlers = get_collaboration_command_handlers()
                cmd = ChangeCollaboratorRoleCommand(
                    event_id=event.id,
                    actor_id=request.user.id,
                    collaborator_id=collaborator_id,
                    new_role=new_role,
                )
                result = handlers.change_role(cmd)
                uow.commit()
        except AuthorizationError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_403_FORBIDDEN)
        except CollaboratorNotFound:
            return Response(
                {"error": "Collaborator not found."}, status=status.HTTP_404_NOT_FOUND
            )
        except ValueError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        return Response(
            {
                "id": str(result.id),
                "event_id": str(result.event_id),
                "user_id": str(result.user_id),
                "role": result.role,
                "is_active": result.is_active,
            }
        )

    def delete(self, request, event_id, collaborator_id):
        event = getattr(request, "event", None)
        if not event:
            return Response({"error": "Not found"}, status=status.HTTP_404_NOT_FOUND)

        try:
            with get_unit_of_work() as uow:
                handlers = get_collaboration_command_handlers()
                cmd = RemoveCollaboratorCommand(
                    event_id=event.id,
                    actor_id=request.user.id,
                    collaborator_id=collaborator_id,
                )
                handlers.remove_collaborator(cmd)
                uow.commit()
        except AuthorizationError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_403_FORBIDDEN)
        except CollaboratorNotFound:
            return Response(
                {"error": "Collaborator not found."}, status=status.HTTP_404_NOT_FOUND
            )

        return Response(status=status.HTTP_204_NO_CONTENT)
