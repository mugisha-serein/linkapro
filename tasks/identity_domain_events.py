from __future__ import annotations

import logging
import uuid
from datetime import timedelta

from celery import shared_task
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from application.notifications.event_map import (
    IDENTITY_EVENT_TO_TEMPLATE,
    identity_notification_context,
)
from infrastructure.identity.django_session_revocation import revoke_user_sessions
from interface.identity.models import IdentityDomainEventOutbox, User

logger = logging.getLogger(__name__)
MAX_IDENTITY_EVENT_ATTEMPTS = 5
EVENT_TO_TEMPLATE = IDENTITY_EVENT_TO_TEMPLATE


@shared_task(
    bind=True,
    name="tasks.identity_domain_events.publish_identity_domain_event_task",
    max_retries=0,
)
def publish_identity_domain_event_task(self, event_id: str) -> bool:
    return publish_identity_domain_event(event_id)


@shared_task(name="tasks.identity_domain_events.retry_due_identity_domain_events_task")
def retry_due_identity_domain_events_task(batch_size: int = 50) -> dict:
    now = timezone.now()
    ids = list(
        IdentityDomainEventOutbox.objects.filter(
            status=IdentityDomainEventOutbox.Status.PENDING,
        )
        .filter(next_attempt_at__isnull=True)
        .order_by("created_at")
        .values_list("id", flat=True)[:batch_size]
    )
    due_ids = list(
        IdentityDomainEventOutbox.objects.filter(
            status=IdentityDomainEventOutbox.Status.PENDING,
            next_attempt_at__lte=now,
        )
        .order_by("next_attempt_at", "created_at")
        .values_list("id", flat=True)[: max(0, batch_size - len(ids))]
    )
    published = 0
    failed = 0
    for event_id in [*ids, *due_ids]:
        try:
            if publish_identity_domain_event(event_id):
                published += 1
        except Exception:  # noqa: BLE001 - deliberate boundary catch
            failed += 1
    return {
        "attempted": len(ids) + len(due_ids),
        "published": published,
        "failed": failed,
    }


def publish_identity_domain_event(event_id: str | uuid.UUID) -> bool:
    with transaction.atomic():
        try:
            event = IdentityDomainEventOutbox.objects.select_for_update().get(
                id=event_id
            )
        except IdentityDomainEventOutbox.DoesNotExist:
            return False
        if event.status == IdentityDomainEventOutbox.Status.PUBLISHED:
            return True
        if event.status == IdentityDomainEventOutbox.Status.FAILED:
            return False
        event.status = IdentityDomainEventOutbox.Status.PROCESSING
        event.attempts += 1
        event.save(update_fields=["status", "attempts", "updated_at"])

    try:
        _consume_identity_event(event)
        with transaction.atomic():
            event = IdentityDomainEventOutbox.objects.select_for_update().get(
                id=event_id
            )
            event.status = IdentityDomainEventOutbox.Status.PUBLISHED
            event.published_at = timezone.now()
            event.last_error = None
            event.next_attempt_at = None
            event.save(
                update_fields=[
                    "status",
                    "published_at",
                    "last_error",
                    "next_attempt_at",
                    "updated_at",
                ]
            )
        try:
            _enqueue_email_notification(event)
        except Exception:
            logger.exception(
                "identity_notification_enqueue_failed",
                extra={"event_id": str(event.id), "event_type": event.event_type},
            )
        return True
    except Exception as exc:
        _mark_failed_or_pending(event_id, exc)
        raise


def _enqueue_email_notification(event: IdentityDomainEventOutbox) -> None:
    template = EVENT_TO_TEMPLATE.get(event.event_type)
    if not template:
        return

    notifications = _notifications_for_event(event, template)
    if not notifications:
        return

    from tasks.notifications import send_email_task

    for notification in notifications:
        send_email_task.delay(**notification)


def _notifications_for_event(
    event: IdentityDomainEventOutbox, template: str
) -> list[dict]:
    if event.event_type == "UserEmailChanged":
        # An email change produces two notifications: a security alert to the
        # previous address (the account may have been taken over) and a
        # confirm-the-new-address email to the new one.
        return _email_changed_notifications(event)

    user = User.objects.filter(id=event.aggregate_id).only("id", "email").first()
    if user is None or not user.email:
        return []

    return [
        {
            "to": user.email,
            "template": template,
            "context": identity_notification_context(
                email=user.email,
                cta_url=_account_security_url(),
            ),
        }
    ]


def _email_changed_notifications(event: IdentityDomainEventOutbox) -> list[dict]:
    payload = event.payload or {}
    previous_email = str(payload.get("previous_email") or "").strip().lower()
    new_email = str(payload.get("new_email") or "").strip().lower()
    if not previous_email or not new_email:
        return []

    notifications = [
        {
            "to": previous_email,
            "template": "email_changed_confirmation",
            "context": {
                "previous_email": previous_email,
                "new_email": new_email,
                "cta_url": _account_security_url(),
            },
        }
    ]

    challenge_id = payload.get("verification_challenge_id")
    if challenge_id:
        verify_url = _build_new_email_verification_url(
            event.aggregate_id,
            challenge_id,
        )
        context = {
            "email": new_email,
            "verify_url": verify_url,
        }
        timeout = getattr(settings, "EMAIL_VERIFICATION_TIMEOUT", None)
        if timeout:
            context["expiration"] = _format_timeout(timeout)
        notifications.append(
            {
                "to": new_email,
                "template": "email_change_verification",
                "context": context,
            }
        )
    return notifications


def _build_new_email_verification_url(
    user_id: str | uuid.UUID, challenge_id: str | uuid.UUID
) -> str:
    from domain.identity.verification import EmailVerificationToken
    from infrastructure.identity.email_verification_sender import (
        build_email_verification_url,
    )
    from infrastructure.identity.jwt_token_service import JWTTokenService

    token = EmailVerificationToken(
        JWTTokenService().create_email_verification_token(
            str(user_id),
            str(challenge_id),
        )
    )
    return build_email_verification_url(token.reveal_for_email_verification())


def _format_timeout(timeout: timedelta) -> str:
    total_seconds = int(timeout.total_seconds())
    if total_seconds % 86400 == 0:
        days = total_seconds // 86400
        return f"{days} day" if days == 1 else f"{days} days"
    if total_seconds % 3600 == 0:
        hours = total_seconds // 3600
        return f"{hours} hour" if hours == 1 else f"{hours} hours"
    minutes = max(1, total_seconds // 60)
    return f"{minutes} minute" if minutes == 1 else f"{minutes} minutes"


def _frontend_url() -> str:
    return (getattr(settings, "FRONTEND_URL", "") or "").strip().rstrip("/")


def _account_security_url() -> str:
    return f"{_frontend_url()}/account/security"


def _mark_failed_or_pending(event_id: str | uuid.UUID, exc: Exception) -> None:
    with transaction.atomic():
        event = IdentityDomainEventOutbox.objects.select_for_update().get(id=event_id)
        event.last_error = type(exc).__name__
        if event.attempts >= MAX_IDENTITY_EVENT_ATTEMPTS:
            event.status = IdentityDomainEventOutbox.Status.FAILED
            event.next_attempt_at = None
        else:
            event.status = IdentityDomainEventOutbox.Status.PENDING
            delay = min(2**event.attempts, 300)
            event.next_attempt_at = timezone.now() + timedelta(seconds=delay)
        event.save(
            update_fields=["status", "last_error", "next_attempt_at", "updated_at"]
        )


_SESSION_REVOKING_EVENT_REASONS = {
    "UserPasswordChanged": "credential_change",
    "UserEmailChanged": "email_changed",
    "UserTwoFactorEnabled": "two_factor_enabled",
    "UserTwoFactorDisabled": "two_factor_disabled",
    "UserTwoFactorReplaced": "two_factor_replaced",
}


def _consume_identity_event(event: IdentityDomainEventOutbox) -> None:
    reason = _SESSION_REVOKING_EVENT_REASONS.get(event.event_type)
    if reason:
        revoke_user_sessions(
            event.aggregate_id,
            reason=_event_reason(event.payload) or reason,
            bump_auth_token_version=False,
        )


def _event_reason(payload: dict) -> str | None:
    reason = payload.get("reason")
    if isinstance(reason, dict):
        reason = reason.get("value")
    if reason is None:
        return None
    reason = str(reason).strip()
    return reason or None
