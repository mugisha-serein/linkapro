"""Tests for Event lifecycle and status transitions.

Responsibility: Every legal and illegal transition must be tested.
The Event aggregate is the authoritative gatekeeper for lifecycle.

Authoritative lifecycle matrix (no DRAFT):
    ACTIVE  → COMPLETED
    ACTIVE  → CANCELLED
    COMPLETED → ARCHIVED

Terminal states: CANCELLED, ARCHIVED (no transitions out)
Deleted is NOT a lifecycle status — it's a separate aggregate concern.
"""

from datetime import UTC, datetime

import pytest
from freezegun import freeze_time

from domain.events.event.errors import EventInTerminalState, InvalidEventState
from domain.events.event.status import (
    _TRANSITIONS,
    EventStatus,
    InvalidStatusTransition,
    can_transition,
    validate_transition,
)

from .conftest import make_event


class TestValidTransitions:
    """Every legal transition must succeed."""

    def test_active_to_completed_via_complete(self):
        event = make_event(status=EventStatus.ACTIVE)
        event.complete()
        assert event.status is EventStatus.COMPLETED

    def test_completed_to_archived_via_archive(self):
        event = make_event(status=EventStatus.COMPLETED)
        event.archive()
        assert event.status is EventStatus.ARCHIVED

    def test_active_to_cancelled_via_cancel(self):
        event = make_event(status=EventStatus.ACTIVE)
        event.cancel()
        assert event.status is EventStatus.CANCELLED

    def test_transition_status_generic_method(self):
        event = make_event(status=EventStatus.ACTIVE)
        event.transition_status(EventStatus.COMPLETED)
        assert event.status is EventStatus.COMPLETED


class TestForbiddenTransitions:
    """Every illegal transition must be rejected."""

    def test_active_to_archived_rejected(self):
        event = make_event(status=EventStatus.ACTIVE)
        with pytest.raises(InvalidStatusTransition):
            event.transition_status(EventStatus.ARCHIVED)

    def test_completed_to_active_rejected(self):
        event = make_event(status=EventStatus.COMPLETED)
        with pytest.raises(InvalidStatusTransition):
            event.transition_status(EventStatus.ACTIVE)

    def test_completed_to_cancelled_rejected(self):
        """COMPLETED → CANCELLED is NOT allowed. Only COMPLETED → ARCHIVED."""
        event = make_event(status=EventStatus.COMPLETED)
        with pytest.raises(InvalidStatusTransition):
            event.transition_status(EventStatus.CANCELLED)


class TestTerminalStateGuards:
    """Terminal states (archived, cancelled) reject all transitions."""

    def test_archived_rejects_all_transitions(self):
        for target in EventStatus:
            if target is EventStatus.ARCHIVED:
                continue
            event = make_event(status=EventStatus.ARCHIVED)
            with pytest.raises(EventInTerminalState):
                event.transition_status(target)

    def test_cancelled_rejects_all_transitions(self):
        for target in EventStatus:
            if target is EventStatus.CANCELLED:
                continue
            event = make_event(status=EventStatus.CANCELLED)
            with pytest.raises(EventInTerminalState):
                event.transition_status(target)

    def test_terminal_transition_does_not_mutate_event(self):
        event = make_event(status=EventStatus.ARCHIVED)
        original_status = event.status
        with pytest.raises(EventInTerminalState):
            event.transition_status(EventStatus.ACTIVE)
        assert event.status is original_status

    def test_transition_updates_updated_at(self):
        event = make_event(status=EventStatus.ACTIVE)
        frozen = datetime(2025, 7, 1, 8, 0, 0, tzinfo=UTC)
        with freeze_time(frozen):
            event.complete()
        assert event.updated_at == frozen

    def test_failed_transition_preserves_updated_at(self):
        event = make_event(status=EventStatus.ARCHIVED)
        original_updated = event.updated_at
        with pytest.raises(EventInTerminalState):
            event.transition_status(EventStatus.ACTIVE)
        assert event.updated_at == original_updated


class TestDeletedEventTransitionGuard:
    """Deleted events must not be able to transition status."""

    def test_deleted_event_cannot_transition_status(self):
        event = make_event()
        event.soft_delete()
        with pytest.raises(InvalidEventState, match="deleted"):
            event.transition_status(EventStatus.COMPLETED)

    def test_deleted_event_cannot_complete(self):
        event = make_event()
        event.soft_delete()
        with pytest.raises(InvalidEventState, match="deleted"):
            event.complete()

    def test_deleted_event_cannot_cancel(self):
        event = make_event()
        event.soft_delete()
        with pytest.raises(InvalidEventState, match="deleted"):
            event.cancel()


class TestConvenienceLifecycleMethods:
    """complete/cancel/archive as convenience wrappers."""

    def test_complete_from_active(self):
        event = make_event(status=EventStatus.ACTIVE)
        event.complete()
        assert event.status is EventStatus.COMPLETED

    def test_complete_from_non_active_rejected(self):
        event = make_event(status=EventStatus.CANCELLED)
        with pytest.raises(EventInTerminalState):
            event.complete()

    def test_archive_from_completed(self):
        event = make_event(status=EventStatus.COMPLETED)
        event.archive()
        assert event.status is EventStatus.ARCHIVED

    def test_archive_from_non_completed_rejected(self):
        event = make_event(status=EventStatus.ACTIVE)
        with pytest.raises(InvalidStatusTransition):
            event.archive()

    def test_cancel_from_active(self):
        event = make_event(status=EventStatus.ACTIVE)
        event.cancel()
        assert event.status is EventStatus.CANCELLED

    def test_cancel_from_completed_rejected(self):
        """Cancel from COMPLETED is NOT allowed — only COMPLETED → ARCHIVED."""
        event = make_event(status=EventStatus.COMPLETED)
        with pytest.raises(InvalidStatusTransition):
            event.cancel()

    def test_cancel_from_archived_rejected(self):
        event = make_event(status=EventStatus.ARCHIVED)
        with pytest.raises(EventInTerminalState):
            event.cancel()

    def test_cancel_from_already_cancelled_rejected(self):
        event = make_event(status=EventStatus.CANCELLED)
        with pytest.raises(EventInTerminalState):
            event.cancel()


class TestStatusModuleFunctions:
    """Test the standalone status module functions."""

    def test_validate_transition_accepts_valid(self):
        validate_transition(EventStatus.ACTIVE, EventStatus.COMPLETED)

    def test_validate_transition_rejects_invalid(self):
        with pytest.raises(InvalidStatusTransition):
            validate_transition(EventStatus.ACTIVE, EventStatus.ARCHIVED)

    def test_can_transition_true(self):
        assert can_transition(EventStatus.ACTIVE, EventStatus.COMPLETED) is True

    def test_can_transition_false(self):
        assert can_transition(EventStatus.ACTIVE, EventStatus.ARCHIVED) is False

    def test_can_transition_archived_to_anything_false(self):
        for target in EventStatus:
            assert can_transition(EventStatus.ARCHIVED, target) is False

    def test_can_transition_cancelled_to_anything_false(self):
        for target in EventStatus:
            assert can_transition(EventStatus.CANCELLED, target) is False

    def test_transitions_mapping_completeness(self):
        """Every EventStatus has a transition entry."""
        for status in EventStatus:
            assert status in _TRANSITIONS

    def test_event_status_is_str_enum(self):
        assert isinstance(EventStatus.ACTIVE, str)
        assert EventStatus.ACTIVE == "active"

    def test_active_only_transitions_to_completed_or_cancelled(self):
        """ACTIVE → {COMPLETED, CANCELLED} are the only allowed transitions from ACTIVE."""
        assert _TRANSITIONS[EventStatus.ACTIVE] == {
            EventStatus.COMPLETED,
            EventStatus.CANCELLED,
        }

    def test_completed_only_transitions_to_archived(self):
        """COMPLETED → ARCHIVED is the only allowed transition from COMPLETED."""
        assert _TRANSITIONS[EventStatus.COMPLETED] == {EventStatus.ARCHIVED}
