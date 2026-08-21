"""Views for managing guest RSVP invitations and reminders.

Endpoints:
    POST /events/<event_id>/guests/<guest_id>/send-invitation/   — send invitation
    POST /events/<event_id>/guests/send-bulk-invitations/       — send to all pending
    POST /events/<event_id>/guests/<guest_id>/send-reminder/    — send reminder
    POST /events/<event_id>/guests/send-bulk-reminders/        — remind all pending
    GET  /events/<event_id>/guests/rsvp-summary/               — RSVP tracking stats
    GET  /events/<event_id>/guests/<guest_id>/invitation/      — invitation status
"""

from __future__ import annotations

import secrets

from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from interface.common.permissions import IsEventOwner, IsPlanner
from interface.events.models import GuestEntry, GuestInvitation


def _generate_rsvp_token() -> str:
    return secrets.token_urlsafe(48)


class _GuestInvitationBase(APIView):
    """Shared helpers for invitation views."""

    permission_classes = [IsAuthenticated, IsPlanner, IsEventOwner]

    def _get_event(self, request, event_id):
        return getattr(request, "event", None)

    def _get_guest(self, event, guest_id):
        return GuestEntry.objects.filter(id=guest_id, event=event).first()

    def _ensure_invitation(self, guest):
        """Return the existing GuestInvitation or create a new one."""
        invitation, _created = GuestInvitation.objects.get_or_create(
            guest=guest,
            defaults={"rsvp_token": _generate_rsvp_token()},
        )
        return invitation


class GuestSendInvitationView(_GuestInvitationBase):
    """Send (or resend) an RSVP invitation to a single guest."""

    def post(self, request, event_id, guest_id):
        event = self._get_event(request, event_id)
        if not event:
            return Response({"error": "Not found"}, status=status.HTTP_404_NOT_FOUND)

        guest = self._get_guest(event, guest_id)
        if not guest:
            return Response(
                {"error": "Guest not found"}, status=status.HTTP_404_NOT_FOUND
            )

        if not guest.email:
            return Response(
                {"error": "Guest has no email address."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        invitation = self._ensure_invitation(guest)

        # Dispatch the email via Celery.
        from tasks.notifications import send_email_task

        frontend_url = getattr(
            __import__("django.conf", fromlist=["settings"]).settings,
            "FRONTEND_URL",
            "",
        )
        rsvp_link = f"{frontend_url}/rsvp/{invitation.rsvp_token}"

        send_email_task.delay(
            to=guest.email,
            template="guest_invited",
            context={
                "guest_name": guest.full_name,
                "event_name": event.name,
                "event_date": event.event_date.isoformat(),
                "event_venue": event.venue or "TBD",
                "rsvp_link": rsvp_link,
                "planner_name": (event.planner.get_full_name() or event.planner.email),
            },
        )

        # Update invitation status.
        invitation.status = GuestInvitation.Status.SENT
        invitation.sent_at = timezone.now()
        invitation.save(update_fields=["status", "sent_at", "updated_at"])

        return Response(
            {
                "id": str(invitation.id),
                "status": invitation.status,
                "sent_at": invitation.sent_at.isoformat(),
                "rsvp_token": invitation.rsvp_token,
            },
            status=status.HTTP_200_OK,
        )


class GuestSendBulkInvitationsView(_GuestInvitationBase):
    """Send invitations to all guests who haven't been invited yet."""

    def post(self, request, event_id):
        event = self._get_event(request, event_id)
        if not event:
            return Response({"error": "Not found"}, status=status.HTTP_404_NOT_FOUND)

        guests = (
            GuestEntry.objects.filter(event=event)
            .exclude(email__isnull=True)
            .exclude(email="")
        )

        from django import conf

        from tasks.notifications import send_email_task

        frontend_url = getattr(conf.settings, "FRONTEND_URL", "")
        results = {"sent": 0, "skipped": 0, "failed": 0}

        for guest in guests:
            invitation = self._ensure_invitation(guest)
            if invitation.status not in (
                GuestInvitation.Status.NOT_SENT,
                GuestInvitation.Status.BOUNCED,
            ):
                results["skipped"] += 1
                continue

            try:
                rsvp_link = f"{frontend_url}/rsvp/{invitation.rsvp_token}"
                send_email_task.delay(
                    to=guest.email,
                    template="guest_invited",
                    context={
                        "guest_name": guest.full_name,
                        "event_name": event.name,
                        "event_date": event.event_date.isoformat(),
                        "event_venue": event.venue or "TBD",
                        "rsvp_link": rsvp_link,
                        "planner_name": (
                            event.planner.get_full_name() or event.planner.email
                        ),
                    },
                )
                invitation.status = GuestInvitation.Status.SENT
                invitation.sent_at = timezone.now()
                invitation.save(update_fields=["status", "sent_at", "updated_at"])
                results["sent"] += 1
            except Exception:  # noqa: BLE001
                results["failed"] += 1

        return Response(results, status=status.HTTP_200_OK)


class GuestSendReminderView(_GuestInvitationBase):
    """Send a reminder to a single guest."""

    def post(self, request, event_id, guest_id):
        event = self._get_event(request, event_id)
        if not event:
            return Response({"error": "Not found"}, status=status.HTTP_404_NOT_FOUND)

        guest = self._get_guest(event, guest_id)
        if not guest:
            return Response(
                {"error": "Guest not found"}, status=status.HTTP_404_NOT_FOUND
            )

        if not guest.email:
            return Response(
                {"error": "Guest has no email address."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        invitation = self._ensure_invitation(guest)

        if invitation.reminder_count >= invitation.max_reminders:
            return Response(
                {
                    "error": f"Maximum reminders ({invitation.max_reminders}) already sent."
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        from django import conf

        from tasks.notifications import send_email_task

        frontend_url = getattr(conf.settings, "FRONTEND_URL", "")
        rsvp_link = f"{frontend_url}/rsvp/{invitation.rsvp_token}"

        send_email_task.delay(
            to=guest.email,
            template="rsvp_reminder",
            context={
                "guest_name": guest.full_name,
                "event_name": event.name,
                "event_date": event.event_date.isoformat(),
                "rsvp_link": rsvp_link,
                "planner_name": (event.planner.get_full_name() or event.planner.email),
            },
        )

        invitation.reminder_count += 1
        invitation.last_reminder_at = timezone.now()
        invitation.status = GuestInvitation.Status.REMINDER_SENT
        invitation.save(
            update_fields=["reminder_count", "last_reminder_at", "status", "updated_at"]
        )

        return Response(
            {
                "id": str(invitation.id),
                "status": invitation.status,
                "reminder_count": invitation.reminder_count,
                "last_reminder_at": invitation.last_reminder_at.isoformat(),
            },
            status=status.HTTP_200_OK,
        )


class GuestSendBulkRemindersView(_GuestInvitationBase):
    """Send reminders to all guests who haven't responded."""

    def post(self, request, event_id):
        event = self._get_event(request, event_id)
        if not event:
            return Response({"error": "Not found"}, status=status.HTTP_404_NOT_FOUND)

        guests = (
            GuestEntry.objects.filter(
                event=event, rsvp_status=GuestEntry.RSVPStatus.PENDING
            )
            .exclude(email__isnull=True)
            .exclude(email="")
        )

        from django import conf

        from tasks.notifications import send_email_task

        frontend_url = getattr(conf.settings, "FRONTEND_URL", "")
        results = {"sent": 0, "skipped": 0, "failed": 0}

        for guest in guests:
            invitation = self._ensure_invitation(guest)
            if invitation.reminder_count >= invitation.max_reminders:
                results["skipped"] += 1
                continue
            if invitation.status == GuestInvitation.Status.NOT_SENT:
                results["skipped"] += 1
                continue

            try:
                rsvp_link = f"{frontend_url}/rsvp/{invitation.rsvp_token}"
                send_email_task.delay(
                    to=guest.email,
                    template="rsvp_reminder",
                    context={
                        "guest_name": guest.full_name,
                        "event_name": event.name,
                        "event_date": event.event_date.isoformat(),
                        "rsvp_link": rsvp_link,
                        "planner_name": (
                            event.planner.get_full_name() or event.planner.email
                        ),
                    },
                )
                invitation.reminder_count += 1
                invitation.last_reminder_at = timezone.now()
                invitation.status = GuestInvitation.Status.REMINDER_SENT
                invitation.save(
                    update_fields=[
                        "reminder_count",
                        "last_reminder_at",
                        "status",
                        "updated_at",
                    ]
                )
                results["sent"] += 1
            except Exception:  # noqa: BLE001
                results["failed"] += 1

        return Response(results, status=status.HTTP_200_OK)


class GuestRsvpSummaryView(_GuestInvitationBase):
    """Return RSVP tracking stats for the event."""

    def get(self, request, event_id):
        event = self._get_event(request, event_id)
        if not event:
            return Response({"error": "Not found"}, status=status.HTTP_404_NOT_FOUND)

        guests = GuestEntry.objects.filter(event=event)
        total = guests.count()
        responded = guests.exclude(rsvp_status=GuestEntry.RSVPStatus.PENDING).count()
        accepted = guests.filter(rsvp_status=GuestEntry.RSVPStatus.ACCEPTED).count()
        declined = guests.filter(rsvp_status=GuestEntry.RSVPStatus.DECLINED).count()
        maybe = guests.filter(rsvp_status=GuestEntry.RSVPStatus.MAYBE).count()
        pending = total - responded

        invitations = GuestInvitation.objects.filter(guest__event=event)
        invited = invitations.exclude(status=GuestInvitation.Status.NOT_SENT).count()
        reminders_sent = sum(i.reminder_count for i in invitations)

        return Response(
            {
                "total_guests": total,
                "accepted": accepted,
                "declined": declined,
                "maybe": maybe,
                "pending": pending,
                "response_rate": round((responded / total * 100), 1) if total else 0,
                "invitations_sent": invited,
                "reminders_sent": reminders_sent,
            },
            status=status.HTTP_200_OK,
        )


class GuestInvitationStatusView(_GuestInvitationBase):
    """Return invitation status for a single guest."""

    def get(self, request, event_id, guest_id):
        event = self._get_event(request, event_id)
        if not event:
            return Response({"error": "Not found"}, status=status.HTTP_404_NOT_FOUND)

        guest = self._get_guest(event, guest_id)
        if not guest:
            return Response(
                {"error": "Guest not found"}, status=status.HTTP_404_NOT_FOUND
            )

        invitation = GuestInvitation.objects.filter(guest=guest).first()
        if not invitation:
            return Response(
                {
                    "status": GuestInvitation.Status.NOT_SENT,
                    "reminder_count": 0,
                },
                status=status.HTTP_200_OK,
            )

        return Response(
            {
                "id": str(invitation.id),
                "status": invitation.status,
                "sent_at": invitation.sent_at.isoformat()
                if invitation.sent_at
                else None,
                "last_reminder_at": (
                    invitation.last_reminder_at.isoformat()
                    if invitation.last_reminder_at
                    else None
                ),
                "reminder_count": invitation.reminder_count,
                "max_reminders": invitation.max_reminders,
                "opened_at": invitation.opened_at.isoformat()
                if invitation.opened_at
                else None,
            },
            status=status.HTTP_200_OK,
        )
