"""Celery task that re-sends email-verification messages to unverified accounts.

New accounts register unverified and cannot log in until their email is
verified. If the registration-time verification email was lost or the dispatch
failed, the user is stuck — this task is the safety net. It runs on the beat
schedule and emails accounts that are still unverified past a grace period,
respecting a per-address cooldown (shared with every other verification-email
send path) so a user who is simply slow to click the link is not spammed.
"""

import logging
from datetime import timedelta

from celery import shared_task
from django.conf import settings
from django.db.models import Q
from django.utils import timezone

from application.identity.errors import UserNotFoundError
from domain.identity.account import AccountStatus
from infrastructure.identity.email_verification_nudge import was_recently_emailed
from interface.identity.models import User
from interface.identity.services import get_request_email_verification_use_case

logger = logging.getLogger(__name__)


def send_missed_verification_emails(
    *,
    grace_minutes: int | None = None,
    batch_size: int = 100,
) -> dict:
    """Send verification emails to unverified accounts older than the grace period.

    Targets accounts whose status is still ``pending_verification`` (or legacy
    rows with a blank status column that read as unverified-but-active). Already
    verified, deactivated, suspended, locked, and recently registered accounts
    are skipped, as are addresses emailed within the cooldown window by any
    flow. Each account is handled independently: a failure for one user is
    logged and counted, never raised, so one bad address cannot stall the batch.

    Returns ``{"attempted": n, "sent": n, "failed": n, "skipped_cooldown": n,
    "skipped_missing": n}``.
    """
    if grace_minutes is None:
        grace_minutes = int(getattr(settings, "VERIFICATION_EMAIL_GRACE_MINUTES", 30))

    cutoff = timezone.now() - timedelta(minutes=grace_minutes)
    candidates = list(
        User.objects.filter(created_at__lte=cutoff)
        .filter(
            Q(status=AccountStatus.PENDING_VERIFICATION.value)
            | (Q(status="") & Q(is_active=True) & Q(is_verified=False))
        )
        .order_by("created_at")
        .values_list("id", "email")[:batch_size]
    )

    use_case = get_request_email_verification_use_case()
    attempted = 0
    sent = 0
    failed = 0
    skipped_cooldown = 0
    skipped_missing = 0

    for user_id, email in candidates:
        attempted += 1
        if was_recently_emailed(email):
            skipped_cooldown += 1
            continue
        email_domain = _email_domain(email)
        masked_email = _mask_email(email)
        try:
            use_case.execute(user_id=user_id)
        except UserNotFoundError:
            # Account vanished between the query and the dispatch — treat it as
            # a skip rather than a hard failure.
            skipped_missing += 1
            logger.warning(
                "verification_reminder_email_skipped",
                extra={
                    "user_id": str(user_id),
                    "email_domain": email_domain,
                    "masked_email": masked_email,
                    "reason": "user_not_found",
                },
            )
            continue
        except Exception as exc:
            failed += 1
            logger.exception(
                "verification_reminder_email_failed",
                extra={
                    "user_id": str(user_id),
                    "email_domain": email_domain,
                    "masked_email": masked_email,
                    "error_type": exc.__class__.__name__,
                },
            )
            continue
        sent += 1
        logger.info(
            "verification_reminder_email_sent",
            extra={
                "user_id": str(user_id),
                "email_domain": email_domain,
                "masked_email": masked_email,
            },
        )

    logger.info(
        "verification_reminder_batch_completed",
        extra={
            "attempted": attempted,
            "sent": sent,
            "failed": failed,
            "skipped_cooldown": skipped_cooldown,
            "skipped_missing": skipped_missing,
        },
    )
    return {
        "attempted": attempted,
        "sent": sent,
        "failed": failed,
        "skipped_cooldown": skipped_cooldown,
        "skipped_missing": skipped_missing,
    }


@shared_task(
    bind=True,
    max_retries=2,
    retry_backoff=True,
    retry_jitter=True,
    name="tasks.verification_tasks.send_missed_verification_emails_task",
)
def send_missed_verification_emails_task(self, batch_size: int = 100) -> dict:
    try:
        return send_missed_verification_emails(batch_size=batch_size)
    except Exception as exc:  # noqa: BLE001 - deliberate boundary catch
        # The per-user loop never raises, so reaching here means the batch
        # itself broke (e.g. a database outage) — retry the whole batch.
        raise self.retry(exc=exc)


def _email_domain(email: str) -> str:
    if "@" not in email:
        return ""
    return email.rsplit("@", 1)[1].lower()


def _mask_email(email: str) -> str:
    if "@" not in email:
        return "***"
    local_part, domain = email.rsplit("@", 1)
    prefix = local_part[:1] if local_part else "*"
    return f"{prefix}***@{domain.lower()}"


__all__ = ["send_missed_verification_emails", "send_missed_verification_emails_task"]
