"""Activity log adapter — centralizes interface model access for cleanup tasks.

Isolates the EventActivityLog model import for background maintenance tasks.
"""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

logger = logging.getLogger(__name__)


def archive_old_activity_logs(days: int) -> int:
    """Archive EventActivityLog rows older than the specified number of days.

    Returns the number of rows archived.
    """
    from django.db import transaction
    from django.utils import timezone

    from infrastructure.events.models import EventActivityLog

    cutoff = timezone.now() - timedelta(days=days)

    with transaction.atomic():
        archived = (
            EventActivityLog.objects.filter(
                is_archived=False,
                created_at__lt=cutoff,
            )
            .select_for_update(skip_locked=True)
            .update(is_archived=True)
        )
    return archived


def delete_old_archived_logs(days: int) -> int:
    """Hard-delete archived EventActivityLog rows older than the specified days.

    Returns the number of rows deleted.
    """
    from django.db import transaction
    from django.utils import timezone

    from infrastructure.events.models import EventActivityLog

    cutoff = timezone.now() - timedelta(days=days)

    with transaction.atomic():
        deleted_count, _ = (
            EventActivityLog.objects.filter(
                is_archived=True,
                created_at__lt=cutoff,
            )
            .select_for_update(skip_locked=True)
            .delete()
        )
    return deleted_count


def get_event_data_for_export(event_id: Any) -> dict | None:
    """Load event data needed for document export.

    Returns a dict with event fields, or None if not found.
    """
    from infrastructure.events.models import Event

    try:
        event = Event.objects.get(id=event_id)
        return {
            "id": event.id,
            "name": event.name,
            "event_type": event.event_type,
            "event_date": event.event_date,
            "venue": event.venue,
            "expected_guests": event.expected_guests,
            "total_budget": event.total_budget,
            "currency": event.currency,
            "country": event.country,
            "status": event.status,
            "planner_id": event.planner_id,
        }
    except Event.DoesNotExist:
        return None
