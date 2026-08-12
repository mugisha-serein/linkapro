"""Email verification sender adapter."""

import logging
from datetime import timedelta

from django.conf import settings

from application.identity.shared.ports import EmailVerificationSender
from domain.identity.verification import EmailVerificationToken
from infrastructure.identity.email_verification_nudge import mark_email_sent
from tasks.notifications import send_email_task

logger = logging.getLogger(__name__)


def build_email_verification_url(token: str) -> str:
    """Build the frontend verification link that carries the signed token.

    Mirrors the password-reset convention: the email carries a clickable link
    into the SPA, which then submits the token to the verify endpoint. The raw
    token never appears in the email context on its own.
    """
    frontend_url = _frontend_url()
    return f"{frontend_url}/auth/verify-email?token={token}"


def _frontend_url() -> str:
    frontend_url = (getattr(settings, "FRONTEND_URL", "") or "").strip().rstrip("/")
    if not frontend_url:
        logger.error(
            "email_backend_misconfigured", extra={"reason": "frontend_url_missing"}
        )
        raise ValueError("FRONTEND_URL is not configured")
    if not settings.DEBUG and not frontend_url.lower().startswith("https://"):
        logger.error(
            "email_backend_misconfigured", extra={"reason": "frontend_url_not_https"}
        )
        raise ValueError("FRONTEND_URL must use HTTPS in production")
    return frontend_url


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


class DjangoEmailVerificationSender(EmailVerificationSender):
    def send_email_verification(
        self, *, to: str, token: EmailVerificationToken
    ) -> None:
        verify_url = build_email_verification_url(token.reveal_for_email_verification())
        context = {"verify_url": verify_url}
        timeout = getattr(settings, "EMAIL_VERIFICATION_TIMEOUT", None)
        if timeout:
            context["expiration"] = _format_timeout(timeout)
        send_email_task.delay(
            to=to,
            template="email_verification",
            context=context,
        )
        # Every successful dispatch counts toward the reminder-task cooldown so
        # a user who just received the email from any flow is not nudged again.
        mark_email_sent(to)


__all__ = ["DjangoEmailVerificationSender", "build_email_verification_url"]
