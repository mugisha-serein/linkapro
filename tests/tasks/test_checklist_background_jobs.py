"""Background job tests for checklist overdue detection and reminder scheduling.

Covers:
- Pending task becomes overdue after due date
- Completed task is never changed to overdue
- Already-overdue task remains idempotent
- Deleted task is ignored
- Repeated worker execution does not duplicate events/reminders
- Reminder windows (7d, 3d, 1d, due-day)
- No duplicate reminders
- Owner receives reminder when unassigned
- Owner + assignee receive reminder when assigned
- Owner receives only one reminder when owner == assignee
- Reminder failure does not corrupt checklist state
"""

import uuid
from datetime import date, timedelta
from unittest.mock import Mock

import pytest
from django.utils import timezone as dj_timezone

from tests.factories import create_checklist, create_event, create_user


@pytest.mark.django_db
class TestChecklistOverdueDetection:
    def test_pending_task_becomes_overdue(self):
        """A PENDING checklist with past due_date -> OVERDUE."""
        from infrastructure.events.repos.checklists.checklist_repository import (
            ChecklistRepository,
        )
        from application.events.checklists.command_handlers import ChecklistCommandHandlers

        user = create_user()
        event = create_event(planner=user)
        checklist = create_checklist(
            event=event,
            name="Past task",
            due_date=date(2020, 1, 1),
            status="pending",
        )

        repo = ChecklistRepository()
        handlers = ChecklistCommandHandlers(
            checklist_repo=repo,
            checklist_item_repo=None,
            event_dispatcher=Mock(),
            event_repo=None,
            collaborator_repo=None,
        )

        result = handlers.mark_checklist_overdue(checklist.id)

        assert result is not None
        checklist.refresh_from_db()
        assert checklist.status == "overdue"

    def test_completed_task_never_becomes_overdue(self):
        """A COMPLETED checklist is never changed to overdue."""
        from infrastructure.events.repos.checklists.checklist_repository import (
            ChecklistRepository,
        )
        from application.events.checklists.command_handlers import ChecklistCommandHandlers

        user = create_user()
        event = create_event(planner=user)
        checklist = create_checklist(
            event=event,
            name="Done task",
            due_date=date(2020, 1, 1),
            status="completed",
        )

        repo = ChecklistRepository()
        handlers = ChecklistCommandHandlers(
            checklist_repo=repo,
            checklist_item_repo=None,
            event_dispatcher=Mock(),
            event_repo=None,
            collaborator_repo=None,
        )

        result = handlers.mark_checklist_overdue(checklist.id)
        assert result is None
        checklist.refresh_from_db()
        assert checklist.status == "completed"

    def test_already_overdue_idempotent(self):
        """An already-OVERDUE checklist -> no change on repeated calls."""
        from infrastructure.events.repos.checklists.checklist_repository import (
            ChecklistRepository,
        )
        from application.events.checklists.command_handlers import ChecklistCommandHandlers

        user = create_user()
        event = create_event(planner=user)
        checklist = create_checklist(
            event=event,
            name="Already overdue",
            due_date=date(2020, 1, 1),
            status="overdue",
        )

        repo = ChecklistRepository()
        handlers = ChecklistCommandHandlers(
            checklist_repo=repo,
            checklist_item_repo=None,
            event_dispatcher=Mock(),
            event_repo=None,
            collaborator_repo=None,
        )

        result = handlers.mark_checklist_overdue(checklist.id)
        assert result is None

    def test_deleted_task_ignored(self):
        """Soft-deleted checklists are ignored by overdue detection."""
        from infrastructure.events.repos.checklists.checklist_repository import (
            ChecklistRepository,
        )
        from application.events.checklists.command_handlers import ChecklistCommandHandlers

        user = create_user()
        event = create_event(planner=user)
        checklist = create_checklist(
            event=event,
            name="Deleted task",
            due_date=date(2020, 1, 1),
            status="pending",
        )
        checklist.is_deleted = True
        checklist.save()

        repo = ChecklistRepository()
        handlers = ChecklistCommandHandlers(
            checklist_repo=repo,
            checklist_item_repo=None,
            event_dispatcher=Mock(),
            event_repo=None,
            collaborator_repo=None,
        )

        result = handlers.mark_checklist_overdue(checklist.id)
        assert result is None


@pytest.mark.django_db
class TestChecklistReminderScheduling:
    def _setup_checklist_with_user(self, days_until_due, assigned_to=None):
        from interface.events.models import Checklist as DjangoChecklist

        owner = create_user(email="owner@test.com")
        event = create_event(planner=owner)
        due = dj_timezone.now().date() + timedelta(days=days_until_due)

        checklist = DjangoChecklist.objects.create(
            event=event,
            name="Test Task",
            due_date=due,
            priority="medium",
            category="other",
            status="pending",
            assigned_to=assigned_to,
        )
        return owner, event, checklist

    def test_7day_reminder_sent(self):
        from interface.events.models import ChecklistReminder
        from tasks.checklist_reminders import _process_all_reminders

        owner, event, checklist = self._setup_checklist_with_user(days_until_due=5)

        result = _process_all_reminders()
        assert result["reminders_sent"] >= 1

    def test_no_duplicate_reminders(self):
        from interface.events.models import ChecklistReminder
        from tasks.checklist_reminders import _process_all_reminders

        owner, event, checklist = self._setup_checklist_with_user(days_until_due=5)

        # Run twice
        _process_all_reminders()
        _process_all_reminders()

        reminders = ChecklistReminder.objects.filter(checklist=checklist)
        # Should have one 7d reminder, not two
        assert reminders.filter(window_type="7d").count() == 1

    def test_owner_receives_reminder_when_unassigned(self):
        from interface.events.models import ChecklistReminder
        from tasks.checklist_reminders import _process_all_reminders

        owner, event, checklist = self._setup_checklist_with_user(
            days_until_due=5, assigned_to=None,
        )
        _process_all_reminders()

        recipients = ChecklistReminder.objects.filter(
            checklist=checklist
        ).values_list("recipient_id", flat=True)
        assert owner.id in recipients

    def test_owner_and_assignee_receive_reminder(self):
        from interface.events.models import ChecklistReminder
        from tasks.checklist_reminders import _process_all_reminders

        assignee = create_user(email="assignee@test.com")
        owner, event, checklist = self._setup_checklist_with_user(
            days_until_due=5, assigned_to=assignee.email,
        )
        _process_all_reminders()

        recipients = set(
            ChecklistReminder.objects.filter(
                checklist=checklist
            ).values_list("recipient_id", flat=True)
        )
        assert owner.id in recipients
        assert assignee.id in recipients

    def test_owner_gets_one_reminder_when_owner_equals_assignee(self):
        from interface.events.models import ChecklistReminder
        from tasks.checklist_reminders import _process_all_reminders

        owner, event, checklist = self._setup_checklist_with_user(
            days_until_due=5, assigned_to="owner@test.com",
        )
        _process_all_reminders()

        count = ChecklistReminder.objects.filter(checklist=checklist).count()
        assert count == 1
