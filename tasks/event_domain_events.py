"""Celery tasks for consuming the event-planning domain event outbox."""

from __future__ import annotations

import logging
import uuid
from datetime import timedelta

from celery import shared_task
from django.db import transaction
from django.utils import timezone

from interface.events.models import EventDomainEventOutbox

logger = logging.getLogger(__name__)
MAX_EVENT_ATTEMPTS = 5
STUCK_PROCESSING_TIMEOUT = timedelta(minutes=5)


@shared_task(
    bind=True,
    name="tasks.event_domain_events.publish_event_domain_event_task",
    max_retries=0,
)
def publish_event_domain_event_task(self, event_id: str) -> bool:
    return publish_event_domain_event(event_id)


@shared_task(name="tasks.event_domain_events.retry_due_event_domain_events_task")
def retry_due_event_domain_events_task(batch_size: int = 50) -> dict:
    """Pick up pending outbox rows that need (re)processing."""
    now = timezone.now()

    # Recover stuck PROCESSING rows — workers that crashed before marking
    # PUBLISHED leave rows in PROCESSING indefinitely.  Reset rows that
    # have been PROCESSING longer than the timeout threshold.
    recovered = _recover_stuck_processing_rows(now)

    # Fresh pending rows with no next_attempt_at yet.
    fresh_ids = list(
        EventDomainEventOutbox.objects.filter(
            status=EventDomainEventOutbox.Status.PENDING,
            next_attempt_at__isnull=True,
        )
        .order_by("created_at")
        .values_list("id", flat=True)[:batch_size]
    )

    # Retriable rows whose back-off window has elapsed.
    due_ids = list(
        EventDomainEventOutbox.objects.filter(
            status=EventDomainEventOutbox.Status.PENDING,
            next_attempt_at__lte=now,
        )
        .order_by("next_attempt_at", "created_at")
        .values_list("id", flat=True)[: max(0, batch_size - len(fresh_ids))]
    )

    published = 0
    failed = 0
    for event_id in [*fresh_ids, *due_ids]:
        try:
            if publish_event_domain_event(event_id):
                published += 1
        except Exception:  # noqa: BLE001 - deliberate boundary catch
            failed += 1

    return {
        "attempted": len(fresh_ids) + len(due_ids),
        "published": published,
        "failed": failed,
        "recovered_stuck": recovered,
    }


def publish_event_domain_event(event_id: str | uuid.UUID) -> bool:
    """Process a single outbox row: mark it processing, run side-effects, mark published."""
    with transaction.atomic():
        try:
            outbox_event = EventDomainEventOutbox.objects.select_for_update().get(
                id=event_id
            )
        except EventDomainEventOutbox.DoesNotExist:
            return False

        if outbox_event.status == EventDomainEventOutbox.Status.PUBLISHED:
            return True
        if outbox_event.status == EventDomainEventOutbox.Status.FAILED:
            return False

        outbox_event.status = EventDomainEventOutbox.Status.PROCESSING
        outbox_event.attempts += 1
        outbox_event.save(update_fields=["status", "attempts", "updated_at"])

    try:
        _consume_event(outbox_event)

        with transaction.atomic():
            outbox_event = EventDomainEventOutbox.objects.select_for_update().get(
                id=event_id
            )
            outbox_event.status = EventDomainEventOutbox.Status.PUBLISHED
            outbox_event.published_at = timezone.now()
            outbox_event.last_error = None
            outbox_event.next_attempt_at = None
            outbox_event.save(
                update_fields=[
                    "status",
                    "published_at",
                    "last_error",
                    "next_attempt_at",
                    "updated_at",
                ]
            )
        return True

    except Exception as exc:
        _mark_failed_or_pending(event_id, exc)
        raise


def _consume_event(outbox_event: EventDomainEventOutbox) -> None:
    """Execute side-effects for a published domain event.

    Notification flow:
      Domain event → outbox → this function → send_email_task → Resend

    Notification failures are logged but do NOT corrupt invitation/
    collaboration state.  The outbox row is still marked PUBLISHED
    because the domain state change (invitation/collaboration) was
    already committed in the UoW.
    """
    logger.info(
        "event_domain_event_consumed",
        extra={
            "outbox_id": str(outbox_event.id),
            "event_type": outbox_event.event_type,
            "aggregate_id": str(outbox_event.aggregate_id),
        },
    )

    # Dispatch notifications for collaboration invitation events.
    _dispatch_invitation_notifications(outbox_event)


def _dispatch_invitation_notifications(outbox_event: EventDomainEventOutbox) -> None:
    """Dispatch email notifications for collaboration invitation events.

    Notification failure is caught and logged — it does NOT re-raise,
    so the outbox row is still marked PUBLISHED.  The domain state
    change (invitation/collaboration) was already committed in the UoW.
    """
    event_type = outbox_event.event_type
    payload = outbox_event.payload or {}

    # Map event types to email templates.
    _NOTIFICATION_MAP = {
        "CollaborationInvitationSent": "collaborator_invited",
        "CollaborationInvitationResent": "collaborator_invited",
    }

    template = _NOTIFICATION_MAP.get(event_type)
    if template is None:
        return

    try:
        _send_invitation_email(outbox_event, template, payload)
    except Exception:
        # Notification failure must NOT corrupt state.
        # Log and continue — the outbox row will still be marked PUBLISHED.
        logger.warning(
            "invitation_notification_failed",
            extra={
                "outbox_id": str(outbox_event.id),
                "event_type": event_type,
                "aggregate_id": str(outbox_event.aggregate_id),
            },
            exc_info=True,
        )


def _send_invitation_email(
    outbox_event: EventDomainEventOutbox,
    template: str,
    payload: dict,
) -> None:
    """Send an invitation email via the existing notification infrastructure.

    Uses the existing `send_email_task` Celery task, which retries
    with backoff.  This function is called from `_consume_event`
    inside the outbox processing task.
    """
    from interface.events.models.collaboration import (
        CollaboratorInvitation as DjangoInvitation,
    )

    invitation_id = payload.get("invitation_id")
    if not invitation_id:
        logger.warning(
            "invitation_notification_missing_invitation_id",
            extra={"outbox_id": str(outbox_event.id)},
        )
        return

    # Load the invitation to get recipient details.
    try:
        invitation = DjangoInvitation.objects.select_related(
            "event", "inviter", "invitee"
        ).get(id=invitation_id)
    except DjangoInvitation.DoesNotExist:
        logger.warning(
            "invitation_notification_invitation_not_found",
            extra={
                "outbox_id": str(outbox_event.id),
                "invitation_id": str(invitation_id),
            },
        )
        return

    invitee_email = invitation.invitee.email
    if not invitee_email:
        logger.warning(
            "invitation_notification_no_invitee_email",
            extra={
                "outbox_id": str(outbox_event.id),
                "invitation_id": str(invitation_id),
            },
        )
        return

    # Build notification context.
    role_display = invitation.get_role_display() if hasattr(invitation, 'get_role_display') else invitation.role

    def _display_name(user):
        """Build a display name from first_name/last_name, fallback to email."""
        parts = [user.first_name, user.last_name]
        name = " ".join(p for p in parts if p).strip()
        return name or user.email

    context = {
        "invitee_name": _display_name(invitation.invitee),
        "inviter_name": _display_name(invitation.inviter),
        "event_name": invitation.event.name,
        "event_date": str(invitation.event.event_date),
        "role_display": role_display,
    }

    # Send via existing notification infrastructure.
    from tasks.notifications import send_email_task

    send_email_task.delay(
        to=invitee_email,
        template=template,
        context=context,
    )

    logger.info(
        "invitation_notification_enqueued",
        extra={
            "outbox_id": str(outbox_event.id),
            "event_type": outbox_event.event_type,
            "template": template,
            "invitee_email": invitee_email,
        },
    )


def _recover_stuck_processing_rows(now) -> int:
    """Reset PROCESSING rows older than STUCK_PROCESSING_TIMEOUT back to PENDING.

    Returns the number of rows recovered.
    """
    threshold = now - STUCK_PROCESSING_TIMEOUT
    recovered = EventDomainEventOutbox.objects.filter(
        status=EventDomainEventOutbox.Status.PROCESSING,
        updated_at__lt=threshold,
    ).update(
        status=EventDomainEventOutbox.Status.PENDING,
        next_attempt_at=None,
        last_error="stuck_processing_recovery",
        updated_at=now,
    )
    if recovered > 0:
        logger.warning(
            "recovered_stuck_processing_rows",
            extra={"count": recovered},
        )
    return recovered


def _mark_failed_or_pending(event_id: str | uuid.UUID, exc: Exception) -> None:
    """Transition an outbox row to FAILED (if retries exhausted) or PENDING with back-off."""
    with transaction.atomic():
        outbox_event = EventDomainEventOutbox.objects.select_for_update().get(
            id=event_id
        )
        outbox_event.last_error = type(exc).__name__
        if outbox_event.attempts >= MAX_EVENT_ATTEMPTS:
            outbox_event.status = EventDomainEventOutbox.Status.FAILED
            outbox_event.next_attempt_at = None
        else:
            outbox_event.status = EventDomainEventOutbox.Status.PENDING
            delay = min(2**outbox_event.attempts, 300)
            outbox_event.next_attempt_at = timezone.now() + timedelta(seconds=delay)
        outbox_event.save(
            update_fields=[
                "status",
                "last_error",
                "next_attempt_at",
                "updated_at",
            ]
        )
