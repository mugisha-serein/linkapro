"""Celery task for scheduling checklist reminders.

Reminds event owners (and assigned users) at key intervals before a
checklist's due date:
- 7 days before
- 3 days before
- 1 day before
- Due day (day of)

Idempotent: uses ChecklistReminder model with unique constraint to
prevent duplicate sends. Uses the existing email notification infrastructure.

Reminder recipients:
- If assigned_to exists: Event Owner + assigned_to
- If assigned_to does not exist: Event Owner
- If owner == assigned_to: send ONE notification only

Architecture:
  Task → Infrastructure adapter → Interface models (isolated)
  Task does NOT import interface.events.models directly.
"""

from __future__ import annotations

import logging
from datetime import timedelta

from celery import shared_task

from domain.shared.utils import utc_now
from infrastructure.events.checklist_reminder_adapter import (
    WINDOW_DUE_DAY,
    WINDOW_ONE_DAY,
    WINDOW_SEVEN_DAYS,
    WINDOW_THREE_DAYS,
    ChecklistForReminder,
    create_or_skip_reminder,
    get_checklists_needing_reminders,
    resolve_assignee_user_id,
)

logger = logging.getLogger(__name__)

# Reminder windows: (days_before_due, window_type)
REMINDER_WINDOWS: list[tuple[int, str]] = [
    (7, WINDOW_SEVEN_DAYS),
    (3, WINDOW_THREE_DAYS),
    (1, WINDOW_ONE_DAY),
    (0, WINDOW_DUE_DAY),
]

WINDOW_LABELS = {
    WINDOW_SEVEN_DAYS: "in 7 days",
    WINDOW_THREE_DAYS: "in 3 days",
    WINDOW_ONE_DAY: "tomorrow",
    WINDOW_DUE_DAY: "today",
}


@shared_task(name="tasks.checklist_reminders.schedule_checklist_reminders")
def schedule_checklist_reminders() -> dict:
    """Schedule reminders for checklists approaching their due date.

    Idempotent: retries are safe; duplicate sends are prevented by
    the database constraint.
    """
    result = _process_all_reminders()
    return result


def _process_all_reminders() -> dict:
    """Core logic extracted for testability without Celery wrapper."""
    today = utc_now().date()
    reminders_sent = 0
    reminders_skipped = 0

    checklists = get_checklists_needing_reminders()

    for checklist in checklists:
        try:
            result = _process_checklist_reminders(checklist, today)
            reminders_sent += result["sent"]
            reminders_skipped += result["skipped"]
        except Exception:
            logger.exception(
                "Failed to process reminders for checklist %s",
                checklist.id,
            )

    logger.info(
        "checklist_reminders sent=%d skipped=%d",
        reminders_sent,
        reminders_skipped,
    )
    return {
        "reminders_sent": reminders_sent,
        "reminders_skipped": reminders_skipped,
    }


def _process_checklist_reminders(
    checklist: ChecklistForReminder,
    today,
) -> dict:
    """Process reminders for a single checklist.

    Returns dict with 'sent' and 'skipped' counts.
    """
    sent = 0
    skipped = 0

    # Determine recipient IDs
    recipient_ids = [checklist.planner_id]

    if checklist.assigned_to:
        assignee_id = resolve_assignee_user_id(
            checklist.assigned_to, checklist.planner_id
        )
        if assignee_id is not None:
            recipient_ids.append(assignee_id)

    # Determine which windows apply
    days_until_due = (checklist.due_date - today).days

    for days_before, window_type in REMINDER_WINDOWS:
        if days_until_due > days_before:
            continue

        for recipient_id in recipient_ids:
            created = create_or_skip_reminder(
                checklist_id=checklist.id,
                event_id=checklist.event_id,
                recipient_id=recipient_id,
                window_type=window_type,
            )
            if created:
                _schedule_reminder_email(
                    recipient_id=recipient_id,
                    checklist=checklist,
                    window_type=window_type,
                    days_until_due=days_until_due,
                )
                sent += 1
                logger.info(
                    "Reminder sent: checklist=%s recipient=%s window=%s",
                    checklist.id,
                    recipient_id,
                    window_type,
                )
            else:
                skipped += 1

    return {"sent": sent, "skipped": skipped}


def _schedule_reminder_email(
    recipient_id,
    checklist: ChecklistForReminder,
    window_type: str,
    days_until_due: int,
) -> None:
    """Schedule reminder email via Celery. Failures must not corrupt state."""
    from infrastructure.events.checklist_reminder_adapter import get_recipient_info

    recipient_info = get_recipient_info(recipient_id)
    if not recipient_info:
        return

    context = {
        "recipient_name": (
            f"{recipient_info['first_name']} {recipient_info['last_name']}".strip()
            or recipient_info["email"]
        ),
        "checklist_name": checklist.name,
        "event_name": checklist.event_name,
        "due_date": checklist.due_date.isoformat(),
        "days_until_due": days_until_due,
        "window_label": WINDOW_LABELS.get(window_type, "soon"),
        "priority": checklist.priority,
    }

    try:
        from tasks.notifications import send_email_task

        send_email_task.delay(
            to=recipient_info["email"],
            template="checklist_reminder",
            context=context,
        )
    except Exception:
        # Email scheduling failure must not affect the reminder tracking.
        logger.exception(
            "Email schedule failed for reminder: checklist=%s recipient=%s",
            checklist.id,
            recipient_id,
        )
