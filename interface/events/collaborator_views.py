"""Views for managing event collaborators.

Endpoints:
    GET    /events/<event_id>/collaborators/          — list collaborators
    POST   /events/<event_id>/collaborators/          — invite a collaborator
    DELETE /events/<event_id>/collaborators/<id>/      — remove a collaborator
    PATCH  /events/<event_id>/collaborators/<id>/      — update role
"""

import logging

from django.conf import settings as django_settings
from django.db import IntegrityError
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from interface.common.permissions import IsEventOwner, IsPlanner
from interface.events.models import EventCollaborator
from interface.identity.models import User

from .collaborator_serializers import (
    EventCollaboratorSerializer,
    InviteCollaboratorSerializer,
)

logger = logging.getLogger(__name__)


class EventCollaboratorListView(APIView):
    """List and invite collaborators for an event."""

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

        # Only the owner can invite collaborators.
        if getattr(request, "event_role", None) != "owner":
            return Response(
                {"error": "Only the event owner can invite collaborators."},
                status=status.HTTP_403_FORBIDDEN,
            )

        serializer = InviteCollaboratorSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        # Resolve the invitee by email.
        try:
            invitee = User.objects.get(email=data["email"])
        except User.DoesNotExist:
            return Response(
                {"email": ["No user found with this email address."]},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Cannot invite yourself.
        if str(invitee.id) == str(request.user.id):
            return Response(
                {"email": ["You cannot invite yourself."]},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Cannot invite the existing event owner.
        if str(invitee.id) == str(event.planner_id):
            return Response(
                {"email": ["This user is already the event owner."]},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Resolve vendor_profile for vendor_read role.
        # If an explicit vendor_profile_id is provided, validate it;
        # otherwise auto-resolve from the invitee's approved profile.
        vendor_profile = None
        if data["role"] == EventCollaborator.Role.VENDOR_READ:
            from interface.vendors.models import VendorProfile

            vendor_profile_id = data.get("vendor_profile_id")
            if vendor_profile_id:
                vendor_profile = VendorProfile.objects.filter(
                    id=vendor_profile_id,
                    user=invitee,
                    status=VendorProfile.Status.APPROVED,
                ).first()
                if not vendor_profile:
                    return Response(
                        {
                            "vendor_profile_id": [
                                "Invalid vendor profile. Must be an approved profile belonging to this user."
                            ]
                        },
                        status=status.HTTP_400_BAD_REQUEST,
                    )
            else:
                # Auto-resolve: find the invitee's approved vendor profile.
                vendor_profile = VendorProfile.objects.filter(
                    user=invitee,
                    status=VendorProfile.Status.APPROVED,
                ).first()
                if not vendor_profile:
                    return Response(
                        {
                            "email": [
                                "This user does not have an approved vendor profile."
                            ]
                        },
                        status=status.HTTP_400_BAD_REQUEST,
                    )

        # Check for existing soft-deleted collaborator — reactivate if found.
        existing = EventCollaborator.objects.filter(
            event=event, user=invitee, is_active=False
        ).first()
        if existing:
            existing.is_active = True
            existing.role = data["role"]
            existing.vendor_profile = vendor_profile
            existing.invited_by = request.user
            existing.removed_at = None
            existing.save(
                update_fields=[
                    "is_active",
                    "role",
                    "vendor_profile",
                    "invited_by",
                    "removed_at",
                    "updated_at",
                ]
            )
            collaborator = existing
        else:
            try:
                collaborator = EventCollaborator.objects.create(
                    event=event,
                    user=invitee,
                    role=data["role"],
                    vendor_profile=vendor_profile,
                    invited_by=request.user,
                )
            except IntegrityError:
                return Response(
                    {"email": ["This user is already a collaborator on this event."]},
                    status=status.HTTP_409_CONFLICT,
                )

        # Send invitation email notification (best-effort, non-blocking).
        email_sent = _send_collaborator_invite_email(
            event=event,
            invitee=invitee,
            inviter=request.user,
            role=data["role"],
        )

        response_data = EventCollaboratorSerializer(collaborator).data
        response_data["email_sent"] = email_sent
        if not email_sent:
            response_data["email_notice"] = (
                "Collaborator added but the invitation email could not be sent. "
                "They can still access the event by logging in."
            )

        return Response(response_data, status=status.HTTP_201_CREATED)


class EventCollaboratorDetailView(APIView):
    """Update or remove a single collaborator."""

    permission_classes = [IsAuthenticated, IsPlanner, IsEventOwner]

    def patch(self, request, event_id, collaborator_id):
        event = getattr(request, "event", None)
        if not event:
            return Response({"error": "Not found"}, status=status.HTTP_404_NOT_FOUND)

        if getattr(request, "event_role", None) != "owner":
            return Response(
                {"error": "Only the event owner can modify collaborators."},
                status=status.HTTP_403_FORBIDDEN,
            )

        collaborator = EventCollaborator.objects.filter(
            id=collaborator_id, event=event
        ).first()
        if not collaborator:
            return Response(
                {"error": "Collaborator not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        new_role = request.data.get("role")
        if new_role and new_role in dict(EventCollaborator.Role.choices):
            collaborator.role = new_role
            collaborator.save(update_fields=["role", "updated_at"])

        return Response(EventCollaboratorSerializer(collaborator).data)

    def delete(self, request, event_id, collaborator_id):
        event = getattr(request, "event", None)
        if not event:
            return Response({"error": "Not found"}, status=status.HTTP_404_NOT_FOUND)

        if getattr(request, "event_role", None) != "owner":
            return Response(
                {"error": "Only the event owner can remove collaborators."},
                status=status.HTTP_403_FORBIDDEN,
            )

        collaborator = EventCollaborator.objects.filter(
            id=collaborator_id, event=event
        ).first()
        if not collaborator:
            return Response(
                {"error": "Collaborator not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        collaborator.is_active = False
        collaborator.removed_at = timezone.now()
        collaborator.save(update_fields=["is_active", "removed_at", "updated_at"])
        return Response(status=status.HTTP_204_NO_CONTENT)


def _send_collaborator_invite_email(*, event, invitee, inviter, role: str) -> bool:
    """Send an email notification when a collaborator is invited.

    Returns True if the email task was dispatched successfully, False otherwise.
    Respects the invitee's notification preferences.
    """
    from interface.events.models import NotificationPreference
    from tasks.notifications import send_email_task

    # Check if the invitee has opted out.
    try:
        prefs = NotificationPreference.objects.filter(user=invitee).first()
        if prefs and not prefs.collaborator_invite:
            logger.info(
                "collaborator_invite_email_skipped_opt_out",
                extra={"event_id": str(event.id), "invitee_email": invitee.email},
            )
            return False
    except Exception:  # noqa: BLE001
        # If we can't check preferences, proceed with sending.
        logger.debug(
            "collaborator_invite_prefs_check_failed",
            extra={"invitee_id": str(invitee.id)},
        )

    role_display = dict(EventCollaborator.Role.choices).get(role, role)
    inviter_display = inviter.get_full_name() or inviter.email
    invitee_display = invitee.get_full_name() or invitee.email

    login_url = getattr(django_settings, "FRONTEND_URL", "") + "/login"

    try:
        send_email_task.delay(
            to=invitee.email,
            template="collaborator_invited",
            context={
                "event_name": event.name,
                "event_date": event.event_date.isoformat(),
                "inviter_name": inviter_display,
                "invitee_name": invitee_display,
                "role_display": role_display,
                "login_url": login_url,
            },
        )
        logger.info(
            "collaborator_invite_email_dispatched",
            extra={"event_id": str(event.id), "invitee_email": invitee.email},
        )
        return True
    except Exception:
        logger.exception(
            "collaborator_invite_email_failed",
            extra={
                "event_id": str(event.id),
                "invitee_email": invitee.email,
            },
        )
        return False
