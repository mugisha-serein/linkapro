"""Celery tasks for activity log retention and cleanup.

Strategy:
  1. Soft-delete (archive) logs older than ARCHIVE_DAYS (default 90).
  2. Hard-delete archived logs older than DELETE_DAYS (default 365).

This keeps the table bounded while preserving recent history.

Architecture:
  Task → Infrastructure adapter → Interface models (isolated)
  Task does NOT import interface.events.models directly.
"""

from __future__ import annotations

import logging
from datetime import timedelta

from celery import shared_task
from django.db import transaction
from django.utils import timezone

logger = logging.getLogger(__name__)

# Configuration — override via Django settings if needed.
ARCHIVE_DAYS = 90  # Soft-delete logs older than this.
DELETE_DAYS = 365  # Hard-delete archived logs older than this.
BATCH_SIZE = 5000  # Rows per batch to avoid long locks.


@shared_task(
    name="tasks.activity_log_cleanup.archive_old_activity_logs",
    acks_late=True,
)
def archive_old_activity_logs_task() -> dict:
    """Soft-delete (archive) EventActivityLog rows older than ARCHIVE_DAYS."""
    from infrastructure.events.models import EventActivityLog

    cutoff = timezone.now() - timedelta(days=ARCHIVE_DAYS)

    with transaction.atomic():
        archived = (
            EventActivityLog.objects.filter(
                is_archived=False,
                created_at__lt=cutoff,
            )
            .select_for_update(skip_locked=True)
            .update(is_archived=True)
        )

    logger.info(
        "activity_log_archive_completed",
        extra={"archived_count": archived, "cutoff_days": ARCHIVE_DAYS},
    )
    return {"archived": archived}


@shared_task(
    name="tasks.activity_log_cleanup.delete_old_archived_logs",
    acks_late=True,
)
def delete_old_archived_logs_task() -> dict:
    """Hard-delete EventActivityLog rows that were archived more than DELETE_DAYS ago."""
    from infrastructure.events.models import EventActivityLog

    cutoff = timezone.now() - timedelta(days=DELETE_DAYS + ARCHIVE_DAYS)

    with transaction.atomic():
        # Batch delete to avoid locking the table for too long.
        ids_to_delete = list(
            EventActivityLog.objects.filter(
                is_archived=True,
                created_at__lt=cutoff,
            ).values_list("id", flat=True)[:BATCH_SIZE]
        )

        if ids_to_delete:
            deleted_count, _ = EventActivityLog.objects.filter(
                id__in=ids_to_delete
            ).delete()
        else:
            deleted_count = 0

    logger.info(
        "activity_log_delete_completed",
        extra={
            "deleted_count": deleted_count,
            "cutoff_days": DELETE_DAYS + ARCHIVE_DAYS,
        },
    )
    return {"deleted": deleted_count}
