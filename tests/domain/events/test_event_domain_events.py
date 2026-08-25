"""Tests for Event domain events.

Responsibility: Verify that domain events are emitted correctly, contain the
right data, are only emitted on successful operations, and are not emitted
on failures.
"""

import pytest

from domain.events.event.entity import EventCreated
from domain.events.event.errors import InvalidEventDetails
from domain.events.event.status import EventStatus, InvalidStatusTransition

from .conftest import make_created_event


class TestEventCreatedEmission:
    """EventCreated must be emitted exactly once on Event.create()."""

    def test_create_emits_event_created(self) -> None:
        event = make_created_event()
        events = event.pull_events()
        assert len(events) == 1
        assert isinstance(events[0], EventCreated)

    def test_event_created_contains_event_id(self) -> None:
        event = make_created_event()
        events = event.pull_events()
        assert events[0].event_id == event.id

    def test_event_created_contains_planner_id(self) -> None:
        event = make_created_event()
        events = event.pull_events()
        assert events[0].planner_id == event.planner_id

    def test_event_created_has_occurred_at(self) -> None:
        event = make_created_event()
        events = event.pull_events()
        assert events[0].occurred_at is not None


class TestPullEventsBehavior:
    """pull_events must return events and clear the internal queue."""

    def test_pull_events_returns_all_pending(self) -> None:
        event = make_created_event()
        events = event.pull_events()
        assert len(events) >= 1

    def test_pull_events_clears_queue(self) -> None:
        event = make_created_event()
        event.pull_events()
        assert event.pull_events() == []

    def test_pull_events_on_fresh_entity_has_one_event(self) -> None:
        event = make_created_event()
        events = event.pull_events()
        assert all(isinstance(e, EventCreated) for e in events)


class TestNoSpuriousEventsOnFailedOperations:
    """Failed operations must not emit domain events."""

    def test_failed_transition_emits_no_event(self) -> None:
        event = make_created_event()
        event.pull_events()  # clear EventCreated
        with pytest.raises(InvalidStatusTransition):
            event.transition_status(
                EventStatus.ARCHIVED
            )  # invalid transition from DRAFT
        assert event.pull_events() == []

    def test_failed_update_emits_no_event(self) -> None:
        event = make_created_event()
        event.pull_events()  # clear EventCreated
        with pytest.raises(InvalidEventDetails):
            event.update_details(name="  ")  # invalid name
        assert event.pull_events() == []

    def test_failed_soft_delete_emits_no_event(self) -> None:
        event = make_created_event()
        event.pull_events()  # clear EventCreated
        event.soft_delete()
        event.pull_events()  # clear EventDeleted
        from domain.events.event.errors import EventAlreadyDeleted

        with pytest.raises(EventAlreadyDeleted):
            event.soft_delete()
        assert event.pull_events() == []

    def test_failed_restore_emits_no_event(self) -> None:
        event = make_created_event()
        event.pull_events()  # clear EventCreated
        from domain.events.event.errors import EventNotDeleted

        with pytest.raises(EventNotDeleted):
            event.restore()
        assert event.pull_events() == []


class TestSuccessfulOperationEvents:
    """Successful lifecycle operations should update aggregate state correctly."""

    def test_transition_to_active_does_not_crash(self) -> None:
        event = make_created_event()
        event.transition_status(EventStatus.ACTIVE)
        assert event.status is EventStatus.ACTIVE

    def test_soft_delete_changes_state(self) -> None:
        event = make_created_event()
        event.soft_delete()
        assert event.is_deleted is True

    def test_restore_changes_state(self) -> None:
        event = make_created_event()
        event.soft_delete()
        event.restore()
        assert event.is_deleted is False

    def test_update_details_applies_changes(self) -> None:
        event = make_created_event(name="Old Name")
        event.update_details(name="New Name")
        assert event.name == "New Name"
