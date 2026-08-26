"""Celery task for automatic completion of due ACTIVE events.

Finds ACTIVE events whose event_date has passed and transitions them
to COMPLETED. Idempotent, transactional, authorized internally, and safe
to retry. Emit the appropriate domain/outbox event exactly according to
the existing architecture.
"""

from __future__ import annotations

import logging

from celery import shared_task

from application.events.event.auto_complete import AutoCompleteService
from infrastructure.events.dispatcher import EventDispatcher
from infrastructure.events.repos.event.event_repository import EventRepository

logger = logging.getLogger(__name__)


@shared_task(name="tasks.event_auto_complete.complete_due_events_task")
def complete_due_events_task() -> dict:
    """Complete all ACTIVE events whose event_date has passed.

    Returns a summary dict with the count of completed events.
    Idempotent — calling multiple times is safe; already-COMPLETED
    events are skipped by the repository query (it only fetches ACTIVE).
    """
    event_repo = EventRepository()
    event_dispatcher = EventDispatcher()
    service = AutoCompleteService(
        event_repo=event_repo,
        event_dispatcher=event_dispatcher,
    )

    completed = service.complete_due_events()
    logger.info("auto_complete_due_events completed=%d", len(completed))

    return {
        "completed_count": len(completed),
        "completed_ids": [str(dto.id) for dto in completed],
    }
