"""Celery task for batch-expiring stale PENDING collaboration invitations.

The domain entity's accept/decline/revoke methods check expiry server-side
on every request, so even without this task, expired invitations are rejected.

This task exists to:
  1. Keep the DB status in sync for queries and UI display
  2. Clean up stale PENDING invitations that nobody will ever act on
  3. Provide a visible audit trail of expired invitations

Schedule: runs periodically via Celery Beat (e.g. every hour).
"""

import logging

from celery import shared_task
from django.utils import timezone as django_timezone

logger = logging.getLogger(__name__)


@shared_task(bind=True, max_retries=3)
def expire_stale_collaboration_invitations(self):
    """Batch-expire all PENDING collaboration invitations past their expires_at.

    This task is idempotent — running it multiple times on the same data
    produces the same result.  It only touches invitations where:
      - status = PENDING
      - expires_at <= now

    Each invitation is expired individually so that partial failures
    don't block other invitations from being processed.
    """
    from infrastructure.events.repos.collaboration.collaborator_invitation_repository import (
        CollaboratorInvitationRepository,
    )
    from interface.events.models.collaboration import (
        CollaboratorInvitation as DjangoInvitation,
    )

    repo = CollaboratorInvitationRepository()
    expired_invitations = repo.list_expired_pending()

    if not expired_invitations:
        logger.debug("No stale collaboration invitations to expire.")
        return {"expired_count": 0}

    expired_count = 0
    failed_count = 0

    for invitation in expired_invitations:
        try:
            # Auto-expire via the domain entity (validates transition).
            invitation.expire()
            repo.save(invitation)
            expired_count += 1
            logger.info(
                "Expired collaboration invitation",
                extra={
                    "invitation_id": str(invitation.id),
                    "event_id": str(invitation.event_id),
                    "invitee_id": str(invitation.invitee_id),
                },
            )
        except Exception:
            failed_count += 1
            logger.exception(
                "Failed to expire collaboration invitation",
                extra={"invitation_id": str(invitation.id)},
            )

    result = {
        "expired_count": expired_count,
        "failed_count": failed_count,
        "total_processed": expired_count + failed_count,
    }
    logger.info("Collaboration invitation expiration batch complete", extra=result)
    return result
