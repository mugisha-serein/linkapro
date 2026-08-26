"""Tests for error propagation and state preservation in event handlers."""

import uuid
from datetime import date
from unittest.mock import Mock

import pytest

from application.events.event.command_handlers import EventCommandHandlers
from application.events.event.commands import (
    CreateEventCommand,
    DeleteEventCommand,
    TransitionEventStatusCommand,
    UpdateEventCommand,
)
from application.events.shared.authorization import AuthorizationError
from domain.events.event.entity import Event
from domain.events.event.errors import (
    EventAlreadyDeleted,
    EventInTerminalState,
    EventNotFound,
    InvalidEventDetails,
    InvalidEventState,
)
from domain.events.event.status import EventStatus
from domain.events.event.value_objects import EventType


@pytest.fixture
def handler():
    repo = Mock(name="event_repo")
    dispatcher = Mock(name="dispatcher")
    collab_repo = Mock(name="collaborator_repo")
    collab_repo.get_by_event_and_user.return_value = None
    return EventCommandHandlers(repo, dispatcher, collab_repo), repo, dispatcher


def _event(**overrides):
    defaults = {
        "id": uuid.uuid4(),
        "planner_id": uuid.uuid4(),
        "name": "Test",
        "event_type": EventType.CORPORATE,
        "event_date": date(2030, 6, 1),
    }
    defaults.update(overrides)
    return Event(**defaults)


class TestCreateEventErrors:
    def test_invalid_event_type_raises_domain_error(self, handler):
        h, repo, _dispatcher = handler
        with pytest.raises(InvalidEventDetails):
            h.create_event(
                CreateEventCommand(
                    actor_id=uuid.uuid4(),
                    name="Test",
                    event_type="bogus",
                    event_date=date(2030, 6, 1),
                )
            )
        repo.save.assert_not_called()

    def test_none_event_type_raises(self, handler):
        h, repo, _ = handler
        with pytest.raises(InvalidEventDetails):
            h.create_event(
                CreateEventCommand(
                    actor_id=uuid.uuid4(),
                    name="Test",
                    event_type=None,
                    event_date=date(2030, 6, 1),
                )
            )
        repo.save.assert_not_called()


class TestUpdateEventErrors:
    def test_nonexistent_event_raises_event_not_found(self, handler):
        h, repo, _ = handler
        repo.get_by_id.return_value = None

        with pytest.raises(EventNotFound):
            h.update_event(
                UpdateEventCommand(
                    event_id=uuid.uuid4(), actor_id=uuid.uuid4(), name="X"
                )
            )
        repo.save.assert_not_called()

    def test_terminal_event_raises_domain_error(self, handler):
        h, repo, _ = handler
        planner = uuid.uuid4()
        event = _event(planner_id=planner, status=EventStatus.ARCHIVED)
        repo.get_by_id.return_value = event

        with pytest.raises(EventInTerminalState):
            h.update_event(
                UpdateEventCommand(event_id=event.id, actor_id=planner, name="Hacked")
            )
        repo.save.assert_not_called()

    def test_deleted_event_raises_domain_error(self, handler):
        h, repo, _ = handler
        planner = uuid.uuid4()
        event = _event(planner_id=planner)
        event.soft_delete()
        repo.get_by_id.return_value = event

        with pytest.raises(InvalidEventState):
            h.update_event(
                UpdateEventCommand(event_id=event.id, actor_id=planner, name="Hacked")
            )
        repo.save.assert_not_called()

    def test_invalid_name_raises_domain_error(self, handler):
        h, repo, _ = handler
        planner = uuid.uuid4()
        event = _event(planner_id=planner)
        repo.get_by_id.return_value = event

        with pytest.raises(InvalidEventDetails):
            h.update_event(
                UpdateEventCommand(event_id=event.id, actor_id=planner, name="  ")
            )
        repo.save.assert_not_called()
        assert event.name == "Test"

    def test_preserves_state_after_validation_failure(self, handler):
        h, repo, _ = handler
        planner = uuid.uuid4()
        event = _event(planner_id=planner, name="Original")
        repo.get_by_id.return_value = event

        with pytest.raises(AuthorizationError):
            h.update_event(
                UpdateEventCommand(
                    event_id=event.id, actor_id=uuid.uuid4(), name="Changed"
                )
            )
        assert event.name == "Original"
        repo.save.assert_not_called()


class TestTransitionStatusErrors:
    def test_nonexistent_event_raises(self, handler):
        h, repo, _ = handler
        repo.get_by_id.return_value = None

        with pytest.raises(EventNotFound):
            h.transition_status(
                TransitionEventStatusCommand(
                    event_id=uuid.uuid4(),
                    actor_id=uuid.uuid4(),
                    target_status="active",
                )
            )

    def test_invalid_status_string_raises(self, handler):
        h, repo, _ = handler
        planner = uuid.uuid4()
        event = _event(planner_id=planner)
        repo.get_by_id.return_value = event

        with pytest.raises(InvalidEventDetails, match="Invalid status"):
            h.transition_status(
                TransitionEventStatusCommand(
                    event_id=event.id, actor_id=planner, target_status="nonexistent"
                )
            )

    def test_terminal_event_raises(self, handler):
        h, repo, _ = handler
        planner = uuid.uuid4()
        event = _event(planner_id=planner, status=EventStatus.CANCELLED)
        repo.get_by_id.return_value = event

        with pytest.raises(EventInTerminalState):
            h.transition_status(
                TransitionEventStatusCommand(
                    event_id=event.id, actor_id=planner, target_status="active"
                )
            )
        repo.save.assert_not_called()

    def test_preserves_status_after_failure(self, handler):
        from domain.events.event.errors import InvalidStatusTransition

        h, repo, _ = handler
        planner = uuid.uuid4()
        event = _event(planner_id=planner, status=EventStatus.ACTIVE)
        repo.get_by_id.return_value = event

        with pytest.raises((EventInTerminalState, InvalidStatusTransition)):
            h.transition_status(
                TransitionEventStatusCommand(
                    event_id=event.id, actor_id=planner, target_status="archived"
                )
            )
        assert event.status is EventStatus.ACTIVE


class TestDeleteEventErrors:
    def test_nonexistent_event_raises(self, handler):
        h, repo, _ = handler
        repo.get_by_id.return_value = None

        with pytest.raises(EventNotFound):
            h.delete_event(
                DeleteEventCommand(event_id=uuid.uuid4(), actor_id=uuid.uuid4())
            )

    def test_double_delete_raises(self, handler):
        h, repo, _ = handler
        planner = uuid.uuid4()
        event = _event(planner_id=planner)
        event.soft_delete()
        repo.get_by_id.return_value = event

        with pytest.raises(EventAlreadyDeleted):
            h.delete_event(DeleteEventCommand(event_id=event.id, actor_id=planner))
        repo.save.assert_not_called()

    def test_archived_event_raises(self, handler):
        h, repo, _ = handler
        planner = uuid.uuid4()
        event = _event(planner_id=planner, status=EventStatus.ARCHIVED)
        repo.get_by_id.return_value = event

        from domain.events.event.errors import InvalidStatusTransition
        with pytest.raises(InvalidStatusTransition):
            h.delete_event(DeleteEventCommand(event_id=event.id, actor_id=planner))
        repo.save.assert_not_called()
