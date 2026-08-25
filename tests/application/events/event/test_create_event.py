"""Tests for the create_event use case.

One responsibility: verify that create_event correctly constructs the
domain aggregate, persists it, dispatches the EventCreated domain event,
and rejects invalid inputs — all without spoofing ownership.
"""

import uuid
from datetime import date
from unittest.mock import Mock

import pytest

from application.events.event.command_handlers import EventCommandHandlers
from application.events.event.commands import CreateEventCommand
from application.events.event.dtos import EventDTO
from domain.events.event.entity import EventCreated
from domain.events.event.errors import InvalidEventDetails
from domain.events.event.value_objects import EventType


@pytest.fixture
def handler():
    repo = Mock(name="event_repo")
    dispatcher = Mock(name="dispatcher")
    return EventCommandHandlers(repo, dispatcher), repo, dispatcher


# ── Successful creation ───────────────────────────────────────


class TestCreateEventSuccess:
    def test_creates_event_with_correct_fields(self, handler):
        h, repo, _ = handler
        actor = uuid.uuid4()
        repo.save.side_effect = lambda e: e

        result = h.create_event(
            CreateEventCommand(
                actor_id=actor,
                name="Kigali Wedding",
                event_type="wedding",
                event_date=date(2026, 8, 15),
                venue="Kigali Arena",
                expected_guests=200,
                total_budget=50000,
            )
        )

        saved = repo.save.call_args[0][0]
        assert saved.name == "Kigali Wedding"
        assert saved.event_type is EventType.WEDDING
        assert saved.event_date == date(2026, 8, 15)
        assert saved.venue == "Kigali Arena"
        assert saved.expected_guests == 200
        assert saved.planner_id == actor
        assert isinstance(result, EventDTO)

    def test_creates_event_with_minimal_fields(self, handler):
        h, repo, _ = handler
        actor = uuid.uuid4()
        repo.save.side_effect = lambda e: e

        result = h.create_event(
            CreateEventCommand(
                actor_id=actor,
                name="Minimal",
                event_type="corporate",
                event_date=date(2026, 6, 1),
            )
        )

        saved = repo.save.call_args[0][0]
        assert saved.venue is None
        assert saved.expected_guests == 0
        assert result.name == "Minimal"

    def test_create_records_event_created_domain_event(self, handler):
        h, repo, dispatcher = handler
        actor = uuid.uuid4()
        repo.save.side_effect = lambda e: e

        h.create_event(
            CreateEventCommand(
                actor_id=actor,
                name="Dispatch Test",
                event_type="corporate",
                event_date=date(2026, 6, 1),
            )
        )

        assert dispatcher.dispatch.call_count == 1
        dispatched = dispatcher.dispatch.call_args[0][0]
        assert isinstance(dispatched, EventCreated)
        assert dispatched.planner_id == actor


# ── Invalid inputs ────────────────────────────────────────────


class TestCreateEventInvalidInputs:
    def test_invalid_event_type_raises(self, handler):
        h, repo, dispatcher = handler
        with pytest.raises(InvalidEventDetails):
            h.create_event(
                CreateEventCommand(
                    actor_id=uuid.uuid4(),
                    name="Bad Type",
                    event_type="bogus",
                    event_date=date(2026, 6, 1),
                )
            )
        repo.save.assert_not_called()
        dispatcher.dispatch.assert_not_called()

    def test_none_event_type_raises(self, handler):
        h, repo, _ = handler
        with pytest.raises(InvalidEventDetails):
            h.create_event(
                CreateEventCommand(
                    actor_id=uuid.uuid4(),
                    name="None Type",
                    event_type=None,
                    event_date=date(2026, 6, 1),
                )
            )
        repo.save.assert_not_called()

    def test_empty_name_raises(self, handler):
        h, repo, _ = handler
        with pytest.raises(InvalidEventDetails):
            h.create_event(
                CreateEventCommand(
                    actor_id=uuid.uuid4(),
                    name="   ",
                    event_type="corporate",
                    event_date=date(2026, 6, 1),
                )
            )
        repo.save.assert_not_called()

    def test_empty_event_type_string_raises(self, handler):
        h, repo, _ = handler
        with pytest.raises(InvalidEventDetails):
            h.create_event(
                CreateEventCommand(
                    actor_id=uuid.uuid4(),
                    name="Empty Type",
                    event_type="",
                    event_date=date(2026, 6, 1),
                )
            )
        repo.save.assert_not_called()

    def test_invalid_create_does_not_save_or_dispatch(self, handler):
        h, repo, dispatcher = handler
        with pytest.raises(InvalidEventDetails):
            h.create_event(
                CreateEventCommand(
                    actor_id=uuid.uuid4(),
                    name="Bad",
                    event_type="",
                    event_date=date(2026, 1, 1),
                )
            )
        repo.save.assert_not_called()
        dispatcher.dispatch.assert_not_called()
