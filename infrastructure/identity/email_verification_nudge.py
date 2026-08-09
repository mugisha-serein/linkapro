"""Best-effort cooldown markers for email-verification sends.

The reminder task must not spam an address that recently received a
verification email from *any* flow (registration, public request, resend, or a
previous reminder run). Every send funnels through
``DjangoEmailVerificationSender`` which marks the address here; the reminder
task consults the same marker. Markers are best-effort — a cache outage must
never crash a send or a batch, so reads fail open and writes swallow errors.
"""

import hashlib
import hmac
import logging
from datetime import timedelta

from django.conf import settings
from django.core.cache import cache

logger = logging.getLogger(__name__)

_NUDGE_KEY_PREFIX = "identity-verification-email-nudge"


def was_recently_emailed(email: str) -> bool:
    """True when the address received a verification email within the cooldown."""
    try:
        return bool(cache.get(_nudge_key(email)))
    except Exception as exc:
        # Fail open: if the cache is down we cannot know, so let the send proceed.
        logger.error(
            "verification_email_nudge_check_failed",
            extra={"error_type": exc.__class__.__name__},
            exc_info=True,
        )
        return False


def mark_email_sent(email: str) -> None:
    """Record that a verification email was just sent to ``email``."""
    try:
        cache.set(_nudge_key(email), "1", timeout=_cooldown_seconds())
    except Exception as exc:
        # Best-effort: a failed marker write must not undo a successful send.
        logger.error(
            "verification_email_nudge_mark_failed",
            extra={"error_type": exc.__class__.__name__},
            exc_info=True,
        )


def _nudge_key(email: str) -> str:
    secret = str(settings.SECRET_KEY).encode("utf-8")
    normalized = str(email or "").strip().lower().encode("utf-8")
    digest = hmac.new(secret, normalized, hashlib.sha256).hexdigest()
    return f"{_NUDGE_KEY_PREFIX}:{digest}"


def _cooldown_seconds() -> int:
    hours = int(getattr(settings, "VERIFICATION_EMAIL_NUDGE_COOLDOWN_HOURS", 24))
    return max(1, int(timedelta(hours=hours).total_seconds()))


__all__ = ["mark_email_sent", "was_recently_emailed"]
