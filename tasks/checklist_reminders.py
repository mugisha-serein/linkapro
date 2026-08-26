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
"""

from __future__ import annotations

import logging
from datetime import timedelta

from celery import shared_task
from django.db import IntegrityError

from domain.shared.utils import utc_now
from interface.events.models import Checklist, ChecklistReminder, Event

logger = logging.getLogger(__name__)

# Reminder windows: (days_before_due, window_type)
REMINDER_WINDOWS: list[tuple[int, str]] = [
    (7, ChecklistReminder.WindowType.SEVEN_DAYS),
    (3, ChecklistReminder.WindowType.THREE_DAYS),
    (1, ChecklistReminder.WindowType.ONE_DAY),
    (0, ChecklistReminder.WindowType.DUE_DAY),
]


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

    # Get all non-deleted, non-completed checklists with a due_date
    checklists = Checklist.objects.filter(
        is_deleted=False,
        status__in=[
            Checklist.Status.PENDING,
            Checklist.Status.OVERDUE,
        ],
    ).select_related("event", "event__planner")

    for checklist in checklists:
        if checklist.due_date is None:
            continue

        try:
            result = _process_checklist_reminders(
                checklist=checklist,
                today=today,
            )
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
    checklist: Checklist,
    today,
) -> dict:
    """Process reminders for a single checklist.

    Returns dict with 'sent' and 'skipped' counts.
    """
    sent = 0
    skipped = 0

    event = checklist.event
    owner = event.planner

    # Determine recipients
    recipients = _determine_recipients(
        owner=owner,
        assigned_to_id=checklist.assigned_to,
    )

    # Determine which windows apply
    days_until_due = (checklist.due_date - today).days

    for days_before, window_type in REMINDER_WINDOWS:
        if days_until_due > days_before:
            continue

        for recipient in recipients:
            try:
                _, created = ChecklistReminder.objects.get_or_create(
                    checklist=checklist,
                    recipient=recipient,
                    window_type=window_type,
                    defaults={"event": event},
                )
                if created:
                    # New reminder created — schedule email (best-effort)
                    _schedule_reminder_email(
                        recipient=recipient,
                        checklist=checklist,
                        window_type=window_type,
                        days_until_due=days_until_due,
                    )
                    sent += 1
                    logger.info(
                        "Reminder sent: checklist=%s recipient=%s window=%s",
                        checklist.id,
                        recipient.email,
                        window_type,
                    )
                else:
                    skipped += 1
            except Exception:
                logger.exception(
                    "Failed to process reminder: checklist=%s recipient=%s window=%s",
                    checklist.id,
                    recipient.email,
                    window_type,
                )

    return {"sent": sent, "skipped": skipped}


def _determine_recipients(owner, assigned_to_id: str | None) -> list:
    """Determine reminder recipients.

    Rules:
    - If assigned_to exists: Event Owner + assigned_to
    - If assigned_to does not exist: Event Owner
    - If owner == assigned_to: send ONE notification only
    """
    recipients = [owner]

    if assigned_to_id:
        from interface.identity.models import User

        try:
            assignee = User.objects.get(email=assigned_to_id)
            if assignee.id != owner.id:
                recipients.append(assignee)
        except User.DoesNotExist:
            logger.warning(
                "Assignee %s not found for reminder — owner only",
                assigned_to_id,
            )

    return recipients


def _schedule_reminder_email(
    recipient,
    checklist: Checklist,
    window_type: str,
    days_until_due: int,
) -> None:
    """Schedule reminder email via Celery. Failures must not corrupt state."""
    window_labels = {
        ChecklistReminder.WindowType.SEVEN_DAYS: "in 7 days",
        ChecklistReminder.WindowType.THREE_DAYS: "in 3 days",
        ChecklistReminder.WindowType.ONE_DAY: "tomorrow",
        ChecklistReminder.WindowType.DUE_DAY: "today",
    }

    context = {
        "recipient_name": getattr(recipient, "first_name", None) or recipient.email,
        "checklist_name": checklist.name,
        "event_name": checklist.event.name,
        "due_date": checklist.due_date.isoformat(),
        "days_until_due": days_until_due,
        "window_label": window_labels.get(window_type, "soon"),
        "priority": checklist.priority,
    }

    try:
        from tasks.notifications import send_email_task
        send_email_task.delay(
            to=recipient.email,
            template="checklist_reminder",
            context=context,
        )
    except Exception:
        # Email scheduling failure must not affect the reminder tracking.
        logger.exception(
            "Email schedule failed for reminder: checklist=%s recipient=%s",
            checklist.id,
            recipient.email,
        )
