"""Application-layer security tests for create event.

Responsibility: verify that the application handler enforces ownership,
rejects past dates, validates event types, and never accepts client-supplied
planner_id/status/etc.
"""

import uuid
from datetime import date, timedelta
from unittest.mock import Mock

import pytest
from freezegun import freeze_time

from application.events.event.command_handlers import EventCommandHandlers
from application.events.event.commands import CreateEventCommand
from application.events.event.dtos import EventDTO
from domain.events.event.errors import InvalidEventDate, InvalidEventDetails
from domain.events.event.value_objects import EventType


@pytest.fixture
def handler():
    repo = Mock(name="event_repo")
    dispatcher = Mock(name="dispatcher")
    repo.save.side_effect = lambda e: e
    return EventCommandHandlers(repo, dispatcher), repo, dispatcher


class TestCreateEventOwnership:
    """Ownership must derive from actor_id, never from client input."""

    def test_planner_id_equals_actor_id(self, handler):
        h, repo, _ = handler
        actor = uuid.uuid4()
        h.create_event(
            CreateEventCommand(
                actor_id=actor,
                name="Ownership Test",
                event_type="wedding",
                event_date=date(2030, 1, 1),
            )
        )
        saved = repo.save.call_args[0][0]
        assert saved.planner_id == actor

    def test_different_actors_get_different_ownership(self, handler):
        h, repo, _ = handler
        actor_a = uuid.uuid4()
        actor_b = uuid.uuid4()

        h.create_event(
            CreateEventCommand(
                actor_id=actor_a, name="A's Event",
                event_type="wedding", event_date=date(2030, 1, 1),
            )
        )
        saved_a = repo.save.call_args_list[-1][0][0]

        h.create_event(
            CreateEventCommand(
                actor_id=actor_b, name="B's Event",
                event_type="corporate", event_date=date(2030, 2, 1),
            )
        )
        saved_b = repo.save.call_args_list[-1][0][0]

        assert saved_a.planner_id == actor_a
        assert saved_b.planner_id == actor_b
        assert saved_a.planner_id != saved_b.planner_id


class TestCreateEventPastDateRejection:
    """Past dates must be rejected at the application layer (via domain)."""

    @freeze_time("2025-06-15")
    def test_past_date_raises(self, handler):
        h, repo, dispatcher = handler
        with pytest.raises(InvalidEventDate):
            h.create_event(
                CreateEventCommand(
                    actor_id=uuid.uuid4(),
                    name="Past Event",
                    event_type="wedding",
                    event_date=date(2025, 6, 14),
                )
            )
        repo.save.assert_not_called()
        dispatcher.dispatch.assert_not_called()

    @freeze_time("2025-06-15")
    def test_today_accepted(self, handler):
        h, repo, _ = handler
        result = h.create_event(
            CreateEventCommand(
                actor_id=uuid.uuid4(),
                name="Today Event",
                event_type="wedding",
                event_date=date(2025, 6, 15),
            )
        )
        assert isinstance(result, EventDTO)

    @freeze_time("2025-06-15")
    def test_future_date_accepted(self, handler):
        h, repo, _ = handler
        result = h.create_event(
            CreateEventCommand(
                actor_id=uuid.uuid4(),
                name="Future Event",
                event_type="corporate",
                event_date=date(2025, 12, 25),
            )
        )
        assert isinstance(result, EventDTO)


class TestCreateEventInvalidEventType:
    """EventType must be validated through EventType.from_value()."""

    def test_invalid_type_raises(self, handler):
        h, repo, dispatcher = handler
        with pytest.raises(InvalidEventDetails):
            h.create_event(
                CreateEventCommand(
                    actor_id=uuid.uuid4(),
                    name="Bad Type",
                    event_type="concert",
                    event_date=date(2030, 1, 1),
                )
            )
        repo.save.assert_not_called()

    def test_arbitrary_custom_type_rejected(self, handler):
        h, repo, dispatcher = handler
        with pytest.raises(InvalidEventDetails):
            h.create_event(
                CreateEventCommand(
                    actor_id=uuid.uuid4(),
                    name="Custom",
                    event_type="my_custom_type",
                    event_date=date(2030, 1, 1),
                )
            )
        repo.save.assert_not_called()

    def test_empty_type_rejected(self, handler):
        h, repo, dispatcher = handler
        with pytest.raises(InvalidEventDetails):
            h.create_event(
                CreateEventCommand(
                    actor_id=uuid.uuid4(),
                    name="Empty Type",
                    event_type="",
                    event_date=date(2030, 1, 1),
                )
            )
        repo.save.assert_not_called()

    def test_none_type_rejected(self, handler):
        h, repo, dispatcher = handler
        with pytest.raises(InvalidEventDetails):
            h.create_event(
                CreateEventCommand(
                    actor_id=uuid.uuid4(),
                    name="None Type",
                    event_type=None,
                    event_date=date(2030, 1, 1),
                )
            )
        repo.save.assert_not_called()


class TestCreateEventInputValidation:
    """Input validation at the application layer."""

    def test_blank_name_rejected(self, handler):
        h, repo, dispatcher = handler
        with pytest.raises(InvalidEventDetails):
            h.create_event(
                CreateEventCommand(
                    actor_id=uuid.uuid4(),
                    name="   ",
                    event_type="wedding",
                    event_date=date(2030, 1, 1),
                )
            )
        repo.save.assert_not_called()

    def test_negative_guests_rejected(self, handler):
        h, repo, dispatcher = handler
        with pytest.raises(InvalidEventDetails):
            h.create_event(
                CreateEventCommand(
                    actor_id=uuid.uuid4(),
                    name="Negative Guests",
                    event_type="wedding",
                    event_date=date(2030, 1, 1),
                    expected_guests=-5,
                )
            )
        repo.save.assert_not_called()

    def test_excessive_guests_rejected(self, handler):
        h, repo, dispatcher = handler
        with pytest.raises(InvalidEventDetails):
            h.create_event(
                CreateEventCommand(
                    actor_id=uuid.uuid4(),
                    name="Too Many Guests",
                    event_type="wedding",
                    event_date=date(2030, 1, 1),
                    expected_guests=200_000,
                )
            )
        repo.save.assert_not_called()

    def test_negative_budget_rejected(self, handler):
        h, repo, dispatcher = handler
        with pytest.raises(InvalidEventDetails):
            h.create_event(
                CreateEventCommand(
                    actor_id=uuid.uuid4(),
                    name="Negative Budget",
                    event_type="wedding",
                    event_date=date(2030, 1, 1),
                    total_budget=-1000,
                )
            )
        repo.save.assert_not_called()


class TestCreateEventAtomicity:
    """Failed creation must not leave partial state."""

    def test_failed_creation_no_save_no_dispatch(self, handler):
        h, repo, dispatcher = handler
        with pytest.raises(InvalidEventDetails):
            h.create_event(
                CreateEventCommand(
                    actor_id=uuid.uuid4(),
                    name="Fail",
                    event_type="bogus",
                    event_date=date(2030, 1, 1),
                )
            )
        repo.save.assert_not_called()
        dispatcher.dispatch.assert_not_called()

    def test_successful_creation_persists_and_dispatches(self, handler):
        h, repo, dispatcher = handler
        h.create_event(
            CreateEventCommand(
                actor_id=uuid.uuid4(),
                name="Success",
                event_type="wedding",
                event_date=date(2030, 1, 1),
            )
        )
        repo.save.assert_called_once()
        dispatcher.dispatch.assert_called_once()
