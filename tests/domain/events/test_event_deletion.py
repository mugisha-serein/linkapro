"""Tests for Event soft delete and restore operations.

Responsibility: Verify that soft_delete and restore enforce all preconditions,
including deleted-state checks, status-state checks, double-delete prevention,
and state preservation on failed operations.

Rules:
- soft_delete: only DRAFT events that are not already deleted
- restore: only deleted DRAFT events
"""

import pytest

from domain.events.event.errors import (
    EventAlreadyDeleted,
    EventInTerminalState,
    EventNotDeleted,
    InvalidEventState,
    InvalidStatusTransition,
)
from domain.events.event.status import EventStatus

from .conftest import make_event


class TestSoftDelete:
    """Soft delete must set is_deleted, update timestamp, and prevent double-delete."""

    def test_soft_delete_sets_flag(self) -> None:
        event = make_event()
        event.soft_delete()
        assert event.is_deleted is True

    def test_soft_delete_updates_timestamp(self) -> None:
        event = make_event()
        original = event.updated_at
        event.soft_delete()
        assert event.updated_at >= original

    def test_soft_delete_from_draft(self) -> None:
        event = make_event()
        event.soft_delete()
        assert event.status is EventStatus.DRAFT
        assert event.is_deleted is True

    def test_soft_delete_preserves_name(self) -> None:
        event = make_event(name="My Wedding")
        event.soft_delete()
        assert event.name == "My Wedding"

    def test_soft_delete_preserves_planner(self) -> None:
        event = make_event()
        pid = event.planner_id
        event.soft_delete()
        assert event.planner_id == pid

    def test_soft_delete_preserves_event_type(self) -> None:
        event = make_event()
        et = event.event_type
        event.soft_delete()
        assert event.event_type == et


class TestSoftDeleteRejection:
    """Cannot delete already-deleted, non-DRAFT, or archived events."""

    def test_double_soft_delete_rejected(self) -> None:
        event = make_event()
        event.soft_delete()
        with pytest.raises(EventAlreadyDeleted):
            event.soft_delete()

    def test_soft_delete_on_active_rejected(self) -> None:
        """Only DRAFT events can be deleted."""
        event = make_event()
        event.transition_status(EventStatus.ACTIVE)
        with pytest.raises(InvalidStatusTransition, match="active"):
            event.soft_delete()

    def test_soft_delete_on_completed_rejected(self) -> None:
        """Only DRAFT events can be deleted."""
        event = make_event()
        event.transition_status(EventStatus.ACTIVE)
        event.transition_status(EventStatus.COMPLETED)
        with pytest.raises(InvalidStatusTransition, match="completed"):
            event.soft_delete()

    def test_soft_delete_on_cancelled_rejected(self) -> None:
        """Only DRAFT events can be deleted."""
        event = make_event()
        event.transition_status(EventStatus.CANCELLED)
        with pytest.raises(InvalidStatusTransition, match="cancelled"):
            event.soft_delete()

    def test_soft_delete_on_archived_rejected(self) -> None:
        event = make_event()
        event.transition_status(EventStatus.ACTIVE)
        event.transition_status(EventStatus.COMPLETED)
        event.transition_status(EventStatus.ARCHIVED)
        with pytest.raises(InvalidStatusTransition, match="archived"):
            event.soft_delete()

    def test_double_delete_preserves_state(self) -> None:
        """Failed double-delete should not change any state."""
        event = make_event()
        event.soft_delete()
        original_updated = event.updated_at
        with pytest.raises(EventAlreadyDeleted):
            event.soft_delete()
        assert event.is_deleted is True
        assert event.updated_at == original_updated


class TestRestore:
    """Restore must clear is_deleted and update timestamp.
    Only deleted DRAFT events can be restored."""

    def test_restore_sets_flag_false(self) -> None:
        event = make_event()
        event.soft_delete()
        event.restore()
        assert event.is_deleted is False

    def test_restore_updates_timestamp(self) -> None:
        event = make_event()
        event.soft_delete()
        original = event.updated_at
        event.restore()
        assert event.updated_at >= original

    def test_restore_preserves_non_deleted_state(self) -> None:
        event = make_event()
        with pytest.raises(EventNotDeleted):
            event.restore()
        assert event.is_deleted is False

    def test_restore_terminal_event_rejected(self) -> None:
        """A deleted event that was also set to terminal status cannot be restored.

        This scenario occurs when events are hydrated from the database in a
        state where both is_deleted=True and status=CANCELLED. We use
        object.__setattr__ to simulate this DB hydration scenario.
        """
        event = make_event()
        event.soft_delete()
        # Simulate DB hydration of a deleted + cancelled event
        object.__setattr__(event, "status", EventStatus.CANCELLED)
        with pytest.raises(InvalidStatusTransition, match="cancelled"):
            event.restore()

    def test_restore_archived_event_rejected(self) -> None:
        """A deleted event in archived state cannot be restored."""
        event = make_event()
        event.soft_delete()
        # Simulate DB hydration of a deleted + archived event
        object.__setattr__(event, "status", EventStatus.ARCHIVED)
        with pytest.raises(InvalidStatusTransition, match="archived"):
            event.restore()

    def test_restore_non_draft_deleted_event_rejected(self) -> None:
        """A deleted ACTIVE event cannot be restored — only deleted DRAFT.

        We simulate a DB hydration scenario where the event was somehow
        deleted while ACTIVE (e.g. historical data corruption or a race condition).
        """
        event = make_event()
        event.soft_delete()
        # Simulate DB hydration: event was ACTIVE when it was deleted
        object.__setattr__(event, "status", EventStatus.ACTIVE)
        with pytest.raises(InvalidStatusTransition, match="active"):
            event.restore()


class TestDeleteRestoreCycle:
    """Combined delete/restore scenarios."""

    def test_delete_restore_cycle(self) -> None:
        event = make_event()
        event.soft_delete()
        assert event.is_deleted is True
        event.restore()
        assert event.is_deleted is False
        event.soft_delete()
        assert event.is_deleted is True

    def test_delete_then_transition_rejected(self) -> None:
        event = make_event()
        event.soft_delete()
        with pytest.raises(InvalidEventState, match="deleted"):
            event.transition_status(EventStatus.ACTIVE)

    def test_delete_restore_update_cycle(self) -> None:
        event = make_event(name="Original")
        event.soft_delete()
        event.restore()
        event.update_details(name="Restored")
        assert event.name == "Restored"
        assert event.is_deleted is False
