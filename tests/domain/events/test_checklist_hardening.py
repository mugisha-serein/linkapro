"""Comprehensive domain tests for the Checklist aggregate.

Covers:
- Required fields (name, due_date)
- Due date validation (past rejected, today/future accepted, datetime rejected)
- Status model (PENDING/OVERDUE/COMPLETED transitions)
- Complete() method
- mark_overdue() method
- soft_delete() restrictions
- Editing restrictions (COMPLETED cannot be edited)
- OVERDUE → PENDING when due_date moved to future
- Category resolver
- Domain events
"""

import re
import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from freezegun import freeze_time

from domain.events.checklists.category_resolver import resolve_category
from domain.events.checklists.entity import Checklist
from domain.events.checklists.errors import (
    ChecklistCompletedError,
    ChecklistNotDeletable,
    ChecklistNotEditable,
    InvalidChecklistDueDate,
    InvalidChecklistItem,
)
from domain.events.checklists.value_objects import (
    ChecklistCategory,
    ChecklistItemStatus,
    ChecklistPriority,
    ChecklistStatus,
    InvalidChecklistStatusTransition,
    InvalidChecklistItemStatusTransition,
    can_checklist_transition,
    validate_checklist_transition,
)
from domain.shared.utils import utc_now


# ── Helpers ─────────────────────────────────────────────────────────


def _make_checklist(
    *,
    name: str = "Book venue",
    due_date: date | None = date(2030, 6, 15),
    status: ChecklistStatus = ChecklistStatus.PENDING,
    priority: ChecklistPriority = ChecklistPriority.MEDIUM,
    category: ChecklistCategory = ChecklistCategory.OTHER,
    assigned_to: str | None = None,
    is_deleted: bool = False,
) -> Checklist:
    return Checklist(
        id=uuid.uuid4(),
        event_id=uuid.uuid4(),
        name=name,
        due_date=due_date,
        status=status,
        priority=priority,
        category=category,
        assigned_to=assigned_to,
        is_deleted=is_deleted,
    )


# ══════════════════════════════════════════════════════════════════════
# DUE DATE RULES
# ══════════════════════════════════════════════════════════════════════


class TestChecklistDueDateRequired:
    def test_creation_requires_due_date(self):
        with pytest.raises(InvalidChecklistDueDate, match="Due date is required"):
            Checklist(
                id=uuid.uuid4(),
                event_id=uuid.uuid4(),
                name="Test",
                due_date=None,
            )

    def test_creation_with_today_accepted(self):
        today = utc_now().date()
        checklist = _make_checklist(due_date=today)
        assert checklist.due_date == today

    def test_creation_with_future_date_accepted(self):
        future = utc_now().date() + timedelta(days=30)
        checklist = _make_checklist(due_date=future)
        assert checklist.due_date == future

    def test_creation_with_past_date_rejected(self):
        past = utc_now().date() - timedelta(days=1)
        with pytest.raises(InvalidChecklistDueDate, match="is in the past"):
            _make_checklist(due_date=past)

    def test_creation_with_datetime_rejected(self):
        with pytest.raises(InvalidChecklistDueDate, match="must be a date, not a datetime"):
            _make_checklist(due_date=datetime(2030, 6, 15, tzinfo=UTC))

    def test_creation_with_invalid_type_rejected(self):
        with pytest.raises(InvalidChecklistDueDate, match="must be a date"):
            _make_checklist(due_date="2030-06-15")  # type: ignore


class TestChecklistDueDateHydration:
    """Existing database records with historical due dates must remain loadable."""

    def test_hydration_with_past_date_accepted(self):
        """Repository-hydrated records with past dates must load safely."""
        checklist = Checklist(
            id=uuid.uuid4(),
            event_id=uuid.uuid4(),
            name="Historical",
            due_date=date(2020, 1, 1),
            _from_database=True,
        )
        assert checklist.due_date == date(2020, 1, 1)


# ══════════════════════════════════════════════════════════════════════
# STATUS MODEL
# ══════════════════════════════════════════════════════════════════════


class TestChecklistStatusTransitions:
    def test_pending_to_completed(self):
        c = _make_checklist()
        actor = uuid.uuid4()
        c.complete(actor)
        assert c.status == ChecklistStatus.COMPLETED

    def test_overdue_to_completed(self):
        c = _make_checklist(status=ChecklistStatus.OVERDUE)
        actor = uuid.uuid4()
        c.complete(actor)
        assert c.status == ChecklistStatus.COMPLETED

    def test_pending_to_overdue(self):
        c = _make_checklist()
        c.mark_overdue()
        assert c.status == ChecklistStatus.OVERDUE

    def test_completed_is_terminal(self):
        c = _make_checklist(status=ChecklistStatus.COMPLETED)
        with pytest.raises(ChecklistCompletedError, match="already-completed"):
            c.complete(uuid.uuid4())

    def test_completed_cannot_be_edited(self):
        c = _make_checklist(status=ChecklistStatus.COMPLETED)
        with pytest.raises(ChecklistCompletedError, match="Cannot update"):
            c.update_metadata(due_date=date(2030, 12, 1))

    def test_completed_cannot_be_renamed(self):
        c = _make_checklist(status=ChecklistStatus.COMPLETED)
        with pytest.raises(ChecklistCompletedError, match="Cannot rename"):
            c.rename("New Name")

    def test_overdue_to_pending_on_future_due_date(self):
        """When an OVERDUE checklist gets a new future due_date → PENDING."""
        c = Checklist(
            id=uuid.uuid4(),
            event_id=uuid.uuid4(),
            name="Overdue task",
            due_date=date(2025, 1, 1),
            status=ChecklistStatus.OVERDUE,
            _from_database=True,
        )
        future_date = utc_now().date() + timedelta(days=30)
        c.update_metadata(due_date=future_date)
        assert c.status == ChecklistStatus.PENDING

    def test_overdue_stays_overdue_on_past_due_date(self):
        """When an OVERDUE checklist gets a past due_date → rejected, stays OVERDUE."""
        c = Checklist(
            id=uuid.uuid4(),
            event_id=uuid.uuid4(),
            name="Overdue task",
            due_date=date(2025, 1, 1),
            status=ChecklistStatus.OVERDUE,
            _from_database=True,
        )
        past_date = utc_now().date() - timedelta(days=5)
        with pytest.raises(InvalidChecklistDueDate):
            c.update_metadata(due_date=past_date)
        assert c.status == ChecklistStatus.OVERDUE

    def test_mark_overdue_idempotent(self):
        """Calling mark_overdue() on an already-overdue checklist is a no-op."""
        c = _make_checklist(status=ChecklistStatus.OVERDUE)
        c.mark_overdue()
        assert c.status == ChecklistStatus.OVERDUE

    def test_mark_overdue_skips_completed(self):
        """Calling mark_overdue() on a completed checklist is a no-op."""
        c = _make_checklist(status=ChecklistStatus.COMPLETED)
        c.mark_overdue()
        assert c.status == ChecklistStatus.COMPLETED

    def test_status_recorded_at_complete(self):
        c = _make_checklist()
        actor = uuid.uuid4()
        with freeze_time(datetime(2025, 6, 1, 12, 0, 0, tzinfo=UTC)):
            c.complete(actor)
        assert c.completed_at == datetime(2025, 6, 1, 12, 0, 0, tzinfo=UTC)
        assert c.completed_by == actor


class TestChecklistStatusValueObject:
    def test_pending_to_completed_allowed(self):
        assert can_checklist_transition(
            ChecklistStatus.PENDING, ChecklistStatus.COMPLETED
        )

    def test_pending_to_overdue_allowed(self):
        assert can_checklist_transition(
            ChecklistStatus.PENDING, ChecklistStatus.OVERDUE
        )

    def test_overdue_to_completed_allowed(self):
        assert can_checklist_transition(
            ChecklistStatus.OVERDUE, ChecklistStatus.COMPLETED
        )

    def test_completed_to_anything_not_allowed(self):
        assert not can_checklist_transition(
            ChecklistStatus.COMPLETED, ChecklistStatus.PENDING
        )
        assert not can_checklist_transition(
            ChecklistStatus.COMPLETED, ChecklistStatus.OVERDUE
        )

    def test_pending_to_pending_not_allowed(self):
        assert not can_checklist_transition(
            ChecklistStatus.PENDING, ChecklistStatus.PENDING
        )


# ══════════════════════════════════════════════════════════════════════
# CREATION DEFAULTS
# ══════════════════════════════════════════════════════════════════════


class TestChecklistCreationDefaults:
    def test_default_priority_is_medium(self):
        c = _make_checklist()
        assert c.priority == ChecklistPriority.MEDIUM

    def test_default_status_is_pending(self):
        c = _make_checklist()
        assert c.status == ChecklistStatus.PENDING

    def test_default_category_is_other(self):
        c = _make_checklist()
        assert c.category == ChecklistCategory.OTHER

    def test_assigned_to_defaults_to_none(self):
        c = _make_checklist()
        assert c.assigned_to is None


# ══════════════════════════════════════════════════════════════════════
# NAME VALIDATION
# ══════════════════════════════════════════════════════════════════════


class TestChecklistNameValidation:
    def test_blank_name_rejected(self):
        with pytest.raises(InvalidChecklistItem, match="must not be blank"):
            _make_checklist(name="")

    def test_whitespace_name_rejected(self):
        with pytest.raises(InvalidChecklistItem, match="must not be blank"):
            _make_checklist(name="   ")

    def test_valid_name_accepted(self):
        c = _make_checklist(name="Book venue")
        assert c.name == "Book venue"


# ══════════════════════════════════════════════════════════════════════
# EDITING
# ══════════════════════════════════════════════════════════════════════


class TestChecklistEditing:
    def test_pending_can_be_edited(self):
        c = _make_checklist()
        c.update_metadata(due_date=date(2030, 12, 1))
        assert c.due_date == date(2030, 12, 1)

    def test_overdue_can_be_edited(self):
        c = _make_checklist(status=ChecklistStatus.OVERDUE)
        c.update_metadata(priority=ChecklistPriority.HIGH)
        assert c.priority == ChecklistPriority.HIGH

    def test_completed_cannot_be_edited(self):
        c = _make_checklist(status=ChecklistStatus.COMPLETED)
        with pytest.raises(ChecklistCompletedError):
            c.update_metadata(name="New Name")

    def test_update_metadata_sets_updated_at(self):
        c = _make_checklist()
        with freeze_time(datetime(2025, 6, 1, tzinfo=UTC)):
            c.update_metadata(due_date=date(2030, 12, 1))
        assert c.updated_at == datetime(2025, 6, 1, tzinfo=UTC)


# ══════════════════════════════════════════════════════════════════════
# SOFT DELETE
# ══════════════════════════════════════════════════════════════════════


class TestChecklistSoftDelete:
    def test_pending_can_be_deleted(self):
        c = _make_checklist()
        c.soft_delete()
        assert c.is_deleted is True
        assert c.deleted_at is not None

    def test_overdue_can_be_deleted(self):
        c = _make_checklist(status=ChecklistStatus.OVERDUE)
        c.soft_delete()
        assert c.is_deleted is True

    def test_completed_cannot_be_deleted(self):
        c = _make_checklist(status=ChecklistStatus.COMPLETED)
        with pytest.raises(ChecklistNotDeletable, match="Cannot delete"):
            c.soft_delete()
        assert c.is_deleted is False

    def test_soft_delete_idempotent(self):
        c = _make_checklist()
        c.soft_delete()
        c.soft_delete()
        assert c.is_deleted is True

    def test_is_mutable_false_when_completed(self):
        c = _make_checklist(status=ChecklistStatus.COMPLETED)
        assert c.is_mutable is False

    def test_is_mutable_false_when_deleted(self):
        c = _make_checklist(is_deleted=True)
        assert c.is_mutable is False

    def test_is_mutable_true_when_pending(self):
        c = _make_checklist()
        assert c.is_mutable is True

    def test_is_mutable_true_when_overdue(self):
        c = _make_checklist(status=ChecklistStatus.OVERDUE)
        assert c.is_mutable is True


# ══════════════════════════════════════════════════════════════════════
# CATEGORY RESOLVER
# ══════════════════════════════════════════════════════════════════════


class TestCategoryResolver:
    def test_explicit_valid_category_used(self):
        result = resolve_category("anything", "venue")
        assert result == ChecklistCategory.VENUE

    def test_explicit_invalid_category_falls_back_to_auto(self):
        result = resolve_category("Book wedding venue", "invalid_cat")
        assert result == ChecklistCategory.VENUE

    def test_venue_keywords(self):
        assert resolve_category("Book wedding venue") == ChecklistCategory.VENUE
        assert resolve_category("Reserve reception hall") == ChecklistCategory.VENUE

    def test_catering_keywords(self):
        assert resolve_category("Book caterer") == ChecklistCategory.CATERING
        assert resolve_category("Menu selection") == ChecklistCategory.CATERING

    def test_photography_keywords(self):
        assert resolve_category("Hire photographer") == ChecklistCategory.PHOTOGRAPHY
        assert resolve_category("Book video shoot") == ChecklistCategory.PHOTOGRAPHY

    def test_decor_keywords(self):
        assert resolve_category("Buy decorations") == ChecklistCategory.DECOR
        assert resolve_category("Floral arrangements") == ChecklistCategory.DECOR

    def test_entertainment_keywords(self):
        assert resolve_category("Book DJ") == ChecklistCategory.ENTERTAINMENT
        assert resolve_category("Hire band") == ChecklistCategory.ENTERTAINMENT

    def test_transportation_keywords(self):
        assert resolve_category("Arrange transport") == ChecklistCategory.TRANSPORTATION

    def test_guest_management_keywords(self):
        assert resolve_category("Prepare guest list") == ChecklistCategory.GUEST_MANAGEMENT
        assert resolve_category("Send invitations") == ChecklistCategory.GUEST_MANAGEMENT

    def test_finance_keywords(self):
        assert resolve_category("Pay vendor invoice") == ChecklistCategory.FINANCE
        assert resolve_category("Settle budget") == ChecklistCategory.FINANCE

    def test_logistics_keywords(self):
        assert resolve_category("Confirm timeline") == ChecklistCategory.LOGISTICS
        assert resolve_category("Rehearsal coordination") == ChecklistCategory.LOGISTICS

    def test_unrecognized_falls_back_to_other(self):
        assert resolve_category("Do the thing") == ChecklistCategory.OTHER

    def test_empty_name_returns_other(self):
        assert resolve_category("") == ChecklistCategory.OTHER

    def test_none_category_auto_resolves(self):
        result = resolve_category("Book wedding venue", None)
        assert result == ChecklistCategory.VENUE


# ══════════════════════════════════════════════════════════════════════
# DOMAIN EVENTS
# ══════════════════════════════════════════════════════════════════════


class TestChecklistItemStatusTransitions:
    """Ensure item-level status machine still works."""

    def test_item_pending_to_in_progress(self):
        from domain.events.checklists.item import ChecklistItem

        item = ChecklistItem(
            id=uuid.uuid4(),
            checklist_id=uuid.uuid4(),
            description="Test",
            status=ChecklistItemStatus.PENDING,
        )
        item.mark_in_progress()
        assert item.status == ChecklistItemStatus.IN_PROGRESS

    def test_item_completed_is_terminal(self):
        from domain.events.checklists.item import ChecklistItem

        item = ChecklistItem(
            id=uuid.uuid4(),
            checklist_id=uuid.uuid4(),
            description="Test",
            status=ChecklistItemStatus.COMPLETED,
        )
        with pytest.raises(InvalidChecklistItemStatusTransition):
            item.mark_in_progress()
