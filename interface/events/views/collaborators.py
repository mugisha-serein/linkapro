"""Views for managing event collaborators and collaboration invitations.

All mutations route through CollaborationCommandHandlers — the application
layer is the single entry point for business operations.

Key architectural separation:
  - INVITATION   = request to establish a collaboration (does NOT grant access)
  - COLLABORATION = active relationship between a user/vendor and an event
  - AUTHORIZATION = determines what the relationship is allowed to do
"""

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from application.events.collaboration.commands import (
    AcceptCollaborationInvitationCommand,
    CancelCollaborationInvitationCommand,
    ChangeCollaboratorRoleCommand,
    DeclineCollaborationInvitationCommand,
    InviteCollaboratorCommand,
    ReactivateCollaboratorCommand,
    RemoveCollaboratorCommand,
    ResendInvitationCommand,
)
from application.events.shared.authorization import AuthorizationError
from domain.events.collaboration.errors import (
    CannotInviteSelf,
    CollaboratorAlreadyExists,
    CollaboratorNotFound,
)
from domain.events.collaboration.invitation import (
    DuplicateInvitationPending,
    InvitationAlreadyAccepted,
    InvitationAlreadyDeclined,
    InvitationExpired,
    InvitationNotFound,
    InvitationRevoked,
)
from interface.common.permissions import IsEventOwner, IsPlanner
from interface.events.services import (
    get_collaboration_command_handlers,
    get_collaboration_query_handlers,
    get_unit_of_work,
)

from ..collaborator_serializers import (
    CollaboratorInvitationSerializer,
    EventCollaboratorSerializer,
    InviteCollaboratorSerializer,
)


class EventCollaboratorListView(APIView):
    """List active collaborators and pending invitations for an event."""

    permission_classes = [IsAuthenticated, IsPlanner, IsEventOwner]

    def get(self, request, event_id):
        event = getattr(request, "event", None)
        if not event:
            return Response({"error": "Not found"}, status=status.HTTP_404_NOT_FOUND)

        try:
            handlers = get_collaboration_query_handlers()
            collab_dtos = handlers.list_collaborators(event.id, include_inactive=False)
            invitation_dtos = handlers.list_pending_invitations(event.id)
        except AuthorizationError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_403_FORBIDDEN)

        collaborators = []
        for dto in collab_dtos:
            collaborators.append(
                {
                    "id": str(dto.id),
                    "type": "collaboration",
                    "event_id": str(dto.event_id),
                    "user_id": str(dto.user_id),
                    "role": dto.role,
                    "vendor_profile_id": str(dto.vendor_profile_id)
                    if dto.vendor_profile_id
                    else None,
                    "is_active": dto.is_active,
                    "invited_by_id": str(dto.invited_by_id),
                    "created_at": dto.created_at.isoformat(),
                    "updated_at": dto.updated_at.isoformat(),
                }
            )

        invitations = []
        for dto in invitation_dtos:
            invitations.append(
                {
                    "id": str(dto.id),
                    "type": "invitation",
                    "event_id": str(dto.event_id),
                    "inviter_id": str(dto.inviter_id),
                    "invitee_id": str(dto.invitee_id),
                    "role": dto.role,
                    "vendor_profile_id": str(dto.vendor_profile_id)
                    if dto.vendor_profile_id
                    else None,
                    "status": dto.status,
                    "expires_at": dto.expires_at.isoformat()
                    if dto.expires_at
                    else None,
                    "accepted_at": dto.accepted_at.isoformat()
                    if dto.accepted_at
                    else None,
                    "declined_at": dto.declined_at.isoformat()
                    if dto.declined_at
                    else None,
                    "revoked_at": dto.revoked_at.isoformat()
                    if dto.revoked_at
                    else None,
                    "created_at": dto.created_at.isoformat(),
                    "updated_at": dto.updated_at.isoformat(),
                }
            )

        return Response(
            {
                "collaborators": collaborators,
                "invitations": invitations,
            }
        )

    def post(self, request, event_id):
        """Create a PENDING invitation to collaborate.

        This does NOT create a collaboration — it creates an invitation.
        The collaboration is only created when the invitation is accepted.
        """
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
        except DuplicateInvitationPending as exc:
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
                "type": "invitation",
                "event_id": str(result.event_id),
                "inviter_id": str(result.inviter_id),
                "invitee_id": str(result.invitee_id),
                "role": result.role,
                "status": result.status,
                "expires_at": result.expires_at.isoformat()
                if result.expires_at
                else None,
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


class CollaborationInvitationAcceptView(APIView):
    """Accept a pending collaboration invitation.

    The invitee calls this endpoint to accept the invitation.
    This creates the active collaboration.

    Authorization: only the invitee can accept their own invitation.
    The event_id is derived from the URL, never from client input.
    """

    permission_classes = [IsAuthenticated]

    def post(self, request, event_id, invitation_id):
        # Fetch event from DB using URL-derived event_id.
        # Do NOT trust client-supplied event_id.
        from interface.events.models import Event

        try:
            event = Event.objects.get(id=event_id, is_deleted=False)
        except Event.DoesNotExist:
            return Response({"error": "Not found"}, status=status.HTTP_404_NOT_FOUND)

        try:
            with get_unit_of_work() as uow:
                handlers = get_collaboration_command_handlers()
                cmd = AcceptCollaborationInvitationCommand(
                    event_id=event.id,
                    actor_id=request.user.id,
                    invitation_id=invitation_id,
                )
                result, is_new = handlers.accept_invitation(cmd)
                uow.commit()
        except AuthorizationError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_403_FORBIDDEN)
        except InvitationNotFound as exc:
            return Response(
                {"error": str(exc)}, status=status.HTTP_404_NOT_FOUND
            )
        except InvitationAlreadyAccepted as exc:
            return Response({"error": str(exc)}, status=status.HTTP_409_CONFLICT)
        except InvitationAlreadyDeclined as exc:
            return Response({"error": str(exc)}, status=status.HTTP_409_CONFLICT)
        except InvitationExpired as exc:
            return Response({"error": str(exc)}, status=status.HTTP_410_GONE)
        except ValueError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        # 201 = new collaboration created, 200 = idempotent re-acceptance
        response_status = status.HTTP_201_CREATED if is_new else status.HTTP_200_OK

        return Response(
            {
                "id": str(result.id),
                "type": "collaboration",
                "event_id": str(result.event_id),
                "user_id": str(result.user_id),
                "role": result.role,
                "is_active": result.is_active,
            },
            status=response_status,
        )


class CollaborationInvitationDeclineView(APIView):
    """Decline a pending collaboration invitation.

    Authorization: only the invitee can decline their own invitation.
    The event_id is derived from the URL, never from client input.
    """

    permission_classes = [IsAuthenticated]

    def post(self, request, event_id, invitation_id):
        # Fetch event from DB using URL-derived event_id.
        # Do NOT trust client-supplied event_id.
        from interface.events.models import Event

        try:
            event = Event.objects.get(id=event_id, is_deleted=False)
        except Event.DoesNotExist:
            return Response({"error": "Not found"}, status=status.HTTP_404_NOT_FOUND)

        try:
            with get_unit_of_work() as uow:
                handlers = get_collaboration_command_handlers()
                cmd = DeclineCollaborationInvitationCommand(
                    event_id=event.id,
                    actor_id=request.user.id,
                    invitation_id=invitation_id,
                )
                handlers.decline_invitation(cmd)
                uow.commit()
        except AuthorizationError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_403_FORBIDDEN)
        except InvitationNotFound as exc:
            return Response(
                {"error": str(exc)}, status=status.HTTP_404_NOT_FOUND
            )
        except InvitationAlreadyDeclined as exc:
            return Response(
                {"error": str(exc)}, status=status.HTTP_409_CONFLICT
            )
        except InvitationAlreadyAccepted as exc:
            return Response(
                {"error": str(exc)}, status=status.HTTP_409_CONFLICT
            )
        except InvitationExpired as exc:
            return Response(
                {"error": str(exc)}, status=status.HTTP_410_GONE
            )
        except ValueError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        return Response(status=status.HTTP_204_NO_CONTENT)


class CollaborationInvitationCancelView(APIView):
    """Cancel a pending collaboration invitation (inviter retracts)."""

    permission_classes = [IsAuthenticated, IsPlanner, IsEventOwner]

    def post(self, request, event_id, invitation_id):
        event = getattr(request, "event", None)
        if not event:
            return Response({"error": "Not found"}, status=status.HTTP_404_NOT_FOUND)

        try:
            with get_unit_of_work() as uow:
                handlers = get_collaboration_command_handlers()
                cmd = CancelCollaborationInvitationCommand(
                    event_id=event.id,
                    actor_id=request.user.id,
                    invitation_id=invitation_id,
                )
                handlers.revoke_invitation(cmd)
                uow.commit()
        except AuthorizationError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_403_FORBIDDEN)
        except InvitationNotFound as exc:
            return Response({"error": str(exc)}, status=status.HTTP_404_NOT_FOUND)
        except InvitationExpired as exc:
            return Response({"error": str(exc)}, status=status.HTTP_410_GONE)
        except ValueError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        return Response(status=status.HTTP_204_NO_CONTENT)


class CollaborationInvitationResendView(APIView):
    """Resend a pending collaboration invitation.

    Invalidates the previous token, generates a new cryptographically
    secure token, and resets the expiration window.

    Authorization: only the event owner can resend.
    The event_id is derived from the URL, never from client input.

    SECURITY: The new token is NEVER exposed in the API response.
    """

    permission_classes = [IsAuthenticated, IsPlanner, IsEventOwner]

    def post(self, request, event_id, invitation_id):
        event = getattr(request, "event", None)
        if not event:
            return Response({"error": "Not found"}, status=status.HTTP_404_NOT_FOUND)

        try:
            with get_unit_of_work() as uow:
                handlers = get_collaboration_command_handlers()
                cmd = ResendInvitationCommand(
                    event_id=event.id,
                    actor_id=request.user.id,
                    invitation_id=invitation_id,
                )
                result = handlers.resend_invitation(cmd)
                uow.commit()
        except AuthorizationError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_403_FORBIDDEN)
        except InvitationNotFound as exc:
            return Response(
                {"error": str(exc)}, status=status.HTTP_404_NOT_FOUND
            )
        except InvitationExpired as exc:
            return Response(
                {"error": str(exc)}, status=status.HTTP_410_GONE
            )
        except ValueError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        # Response does NOT include the token — it is a security credential.
        return Response(
            {
                "id": str(result.id),
                "type": "invitation",
                "event_id": str(result.event_id),
                "inviter_id": str(result.inviter_id),
                "invitee_id": str(result.invitee_id),
                "role": result.role,
                "status": result.status,
                "expires_at": result.expires_at.isoformat()
                if result.expires_at
                else None,
            },
            status=status.HTTP_200_OK,
        )
