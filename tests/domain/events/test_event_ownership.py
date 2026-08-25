"""Tests for Event ownership and sensitive field protection.

Responsibility: Verify that planner_id, id, and other security-sensitive
fields are properly protected against unauthorized mutation.
"""

import pytest

from domain.events.event.errors import UnauthorizedMutation
from domain.events.event.status import EventStatus

from .conftest import make_event, uid


class TestPlannerIdImmutability:
    """planner_id cannot be changed after creation."""

    def test_planner_id_immutable_on_constructed_event(self) -> None:
        event = make_event()
        with pytest.raises(UnauthorizedMutation):
            event.planner_id = uid()

    def test_planner_id_immutable_on_created_event(self) -> None:
        event = make_event()
        with pytest.raises(UnauthorizedMutation):
            event.planner_id = uid()

    def test_planner_id_immutable_even_to_same_value(self) -> None:
        event = make_event()
        original = event.planner_id
        with pytest.raises(UnauthorizedMutation):
            event.planner_id = original

    def test_planner_id_immutable_in_terminal_state(self) -> None:
        event = make_event()
        event.transition_status(EventStatus.ACTIVE)
        event.transition_status(EventStatus.CANCELLED)
        with pytest.raises(UnauthorizedMutation):
            event.planner_id = uid()

    def test_planner_id_immutable_after_soft_delete(self) -> None:
        event = make_event()
        event.soft_delete()
        with pytest.raises(UnauthorizedMutation):
            event.planner_id = uid()

    def test_planner_id_unchanged_after_failed_set(self) -> None:
        event = make_event()
        original = event.planner_id
        with pytest.raises(UnauthorizedMutation):
            event.planner_id = uid()
        assert event.planner_id == original


class TestIdFieldBehavior:
    """id is immutable after construction."""

    def test_id_immutable_after_creation(self) -> None:
        event = make_event()
        original_id = event.id
        with pytest.raises(UnauthorizedMutation):
            event.id = uid()
        assert event.id == original_id

    def test_id_immutable_after_transition(self) -> None:
        event = make_event()
        event.transition_status(EventStatus.ACTIVE)
        with pytest.raises(UnauthorizedMutation):
            event.id = uid()

    def test_id_immutable_after_soft_delete(self) -> None:
        event = make_event()
        event.soft_delete()
        with pytest.raises(UnauthorizedMutation):
            event.id = uid()
