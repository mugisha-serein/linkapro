"""Checklist reminder adapter — centralizes infrastructure persistence access for tasks.

This module encapsulates all Django ORM operations needed by the checklist
reminder task.  It exists because the reminder task needs to:
1. Query checklists with status filtering
2. Create reminder records (idempotent via get_or_create)
3. Query user records for assignees

All persistence model imports are from infrastructure.events.models
(owned by infrastructure) or interface.identity.models (the Identity
bounded context's User model — a cross-context dependency that is
expected and not a violation).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)

# Window type constants matching the ChecklistReminder model.
WINDOW_SEVEN_DAYS = "7d"
WINDOW_THREE_DAYS = "3d"
WINDOW_ONE_DAY = "1d"
WINDOW_DUE_DAY = "due"


@dataclass(frozen=True)
class ChecklistForReminder:
    """Lightweight checklist data for reminder processing."""

    id: Any
    name: str
    due_date: Any
    priority: str
    assigned_to: str | None
    event_id: Any
    event_name: str
    planner_id: Any
    planner_email: str
    planner_first_name: str
    planner_last_name: str


@dataclass(frozen=True)
class ReminderResult:
    """Result of processing reminders for a single checklist."""

    sent: int = 0
    skipped: int = 0


def get_checklists_needing_reminders() -> list[ChecklistForReminder]:
    """Load checklists that are PENDING or OVERDUE and not deleted."""
    from infrastructure.events.models import Checklist

    checklists = Checklist.objects.filter(
        is_deleted=False,
        status__in=[
            Checklist.Status.PENDING,
            Checklist.Status.OVERDUE,
        ],
    ).select_related("event", "event__planner")

    result = []
    for cl in checklists:
        if cl.due_date is None:
            continue
        planner = cl.event.planner
        result.append(
            ChecklistForReminder(
                id=cl.id,
                name=cl.name,
                due_date=cl.due_date,
                priority=cl.priority,
                assigned_to=cl.assigned_to,
                event_id=cl.event_id,
                event_name=cl.event.name,
                planner_id=planner.id,
                planner_email=planner.email,
                planner_first_name=planner.first_name or "",
                planner_last_name=planner.last_name or "",
            )
        )
    return result


def create_or_skip_reminder(
    checklist_id: Any,
    event_id: Any,
    recipient_id: Any,
    window_type: str,
) -> bool:
    """Create a checklist reminder record. Returns True if created, False if skipped.

    Idempotent: uses get_or_create with unique constraint.
    """
    from infrastructure.events.models import Checklist, ChecklistReminder
    from interface.identity.models import User

    try:
        checklist = Checklist.objects.get(id=checklist_id)
        recipient = User.objects.get(id=recipient_id)

        _, created = ChecklistReminder.objects.get_or_create(
            checklist=checklist,
            recipient=recipient,
            window_type=window_type,
            defaults={"event_id": event_id},
        )
        return created
    except Exception:
        logger.exception(
            "Failed to create reminder: checklist=%s recipient=%s window=%s",
            checklist_id,
            recipient_id,
            window_type,
        )
        return False


def get_recipient_info(recipient_id: Any) -> dict | None:
    """Load recipient user info for email context."""
    from interface.identity.models import User

    try:
        user = User.objects.get(id=recipient_id)
        return {
            "email": user.email,
            "first_name": user.first_name or "",
            "last_name": user.last_name or "",
        }
    except User.DoesNotExist:
        return None


def resolve_assignee_user_id(
    assigned_to_email: str, owner_id: Any
) -> Any | None:
    """Resolve an assigned_to email to a user ID.

    Returns None if the assignee is not found or is the owner.
    """
    from interface.identity.models import User

    try:
        assignee = User.objects.get(email=assigned_to_email)
        if assignee.id != owner_id:
            return assignee.id
        return None  # Owner == assignee, no need for separate notification
    except User.DoesNotExist:
        logger.warning(
            "Assignee %s not found for reminder — owner only",
            assigned_to_email,
        )
        return None
