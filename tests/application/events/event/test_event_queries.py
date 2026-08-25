"""Tests for event query handlers."""

import uuid
from datetime import date
from unittest.mock import Mock

import pytest

from application.events.event.dtos import EventDTO
from application.events.event.query_handlers import EventQueryHandlers
from application.events.shared.authorization import AuthorizationError
from domain.events.event.entity import Event
from domain.events.event.errors import EventNotFound
from domain.events.event.value_objects import EventType


@pytest.fixture
def query_handler():
    repo = Mock(name="event_repo")
    collab_repo = Mock(name="collaborator_repo")
    collab_repo.get_by_event_and_user.return_value = None
    return EventQueryHandlers(repo, collab_repo), repo, collab_repo


def _event(*, planner_id, **overrides):
    defaults = {
        "id": uuid.uuid4(),
        "planner_id": planner_id,
        "name": "Test Event",
        "event_type": EventType.CORPORATE,
        "event_date": date(2030, 6, 1),
    }
    defaults.update(overrides)
    return Event(**defaults)


class TestGetEvent:
    def test_returns_dto_for_authorized_owner(self, query_handler):
        h, repo, _ = query_handler
        planner = uuid.uuid4()
        event = _event(planner_id=planner)
        repo.get_by_id.return_value = event

        result = h.get_event(event.id, actor_id=planner)

        assert isinstance(result, EventDTO)
        assert result.id == event.id
        assert result.planner_id == planner

    def test_returns_correct_fields(self, query_handler):
        h, repo, _ = query_handler
        planner = uuid.uuid4()
        event = _event(planner_id=planner, name="Kigali Wedding")
        repo.get_by_id.return_value = event

        result = h.get_event(event.id, actor_id=planner)

        assert result.name == "Kigali Wedding"
        assert result.event_type == "corporate"
        assert result.event_date == date(2030, 6, 1)

    def test_rejects_unauthorized_actor(self, query_handler):
        h, repo, _ = query_handler
        owner = uuid.uuid4()
        attacker = uuid.uuid4()
        event = _event(planner_id=owner)
        repo.get_by_id.return_value = event

        with pytest.raises(AuthorizationError, match="permission"):
            h.get_event(event.id, actor_id=attacker)

    def test_nonexistent_event_raises_not_found(self, query_handler):
        h, repo, _ = query_handler
        repo.get_by_id.return_value = None

        with pytest.raises(EventNotFound):
            h.get_event(uuid.uuid4(), actor_id=uuid.uuid4())


class TestListMyEvents:
    def test_returns_list_of_dtos(self, query_handler):
        h, repo, _ = query_handler
        planner = uuid.uuid4()
        repo.list_by_planner.return_value = [
            _event(planner_id=planner),
            _event(planner_id=planner),
        ]

        result = h.list_my_events(actor_id=planner)

        assert len(result) == 2
        assert all(isinstance(e, EventDTO) for e in result)

    def test_empty_result(self, query_handler):
        h, repo, _ = query_handler
        repo.list_by_planner.return_value = []

        result = h.list_my_events(actor_id=uuid.uuid4())

        assert result == []

    def test_scoped_to_actor_id(self, query_handler):
        h, repo, _ = query_handler
        planner = uuid.uuid4()
        repo.list_by_planner.return_value = []

        h.list_my_events(actor_id=planner)

        repo.list_by_planner.assert_called_once_with(planner)
