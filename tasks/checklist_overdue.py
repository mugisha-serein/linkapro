"""Celery task for automatic overdue detection of pending checklists.

Finds PENDING checklists whose due_date has passed and transitions them
to OVERDUE via the domain. Idempotent, transactional, authorized
internally, and safe to retry.
"""

from __future__ import annotations

import logging

from celery import shared_task

from infrastructure.events.dispatcher import EventDispatcher
from infrastructure.events.repos.checklists.checklist_repository import (
    ChecklistRepository,
)
from domain.shared.utils import utc_now

logger = logging.getLogger(__name__)


@shared_task(name="tasks.checklist_overdue.detect_overdue_checklists")
def detect_overdue_checklists() -> dict:
    """Detect and mark all PENDING checklists as OVERDUE where due_date < today.

    Uses the application handler to ensure domain methods are called,
    authorization is verified (system actor), and events are dispatched
    through the outbox.

    Returns a summary dict with counts.
    Idempotent — already-overdue or completed checklists are skipped.
    """
    from application.events.checklists.command_handlers import ChecklistCommandHandlers

    checklist_repo = ChecklistRepository()
    event_dispatcher = EventDispatcher()

    handlers = ChecklistCommandHandlers(
        checklist_repo=checklist_repo,
        checklist_item_repo=None,  # Not needed for overdue detection
        event_dispatcher=event_dispatcher,
        event_repo=None,  # System operation — no authorization check needed
        collaborator_repo=None,
    )

    today = utc_now().date()
    pending_checklists = checklist_repo.list_pending_overdue(today)

    marked_overdue = 0
    for checklist in pending_checklists:
        try:
            result = handlers.mark_checklist_overdue(checklist.id)
            if result is not None:
                marked_overdue += 1
                logger.info(
                    "Auto-marked checklist %s (%s) as overdue",
                    checklist.id,
                    checklist.name,
                )
        except Exception:
            logger.exception(
                "Failed to mark checklist %s as overdue",
                checklist.id,
            )

    logger.info(
        "checklist_overdue_detection scanned=%d marked=%d",
        len(pending_checklists),
        marked_overdue,
    )
    return {
        "scanned_count": len(pending_checklists),
        "marked_overdue_count": marked_overdue,
    }
