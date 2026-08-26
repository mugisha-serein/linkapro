"""Tests for domain event publication and outbox dispatch behavior."""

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
from domain.events.event.errors import InvalidEventDetails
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


class TestDispatchOnCreate:
    def test_create_dispatches_event_created(self, handler):
        h, repo, dispatcher = handler
        repo.save.side_effect = lambda e: e

        h.create_event(
            CreateEventCommand(
                actor_id=uuid.uuid4(),
                name="Wedding",
                event_type="wedding",
                event_date=date(2030, 8, 15),
            )
        )

        dispatcher.dispatch.assert_called_once()

    def test_create_dispatches_only_once(self, handler):
        h, repo, dispatcher = handler
        repo.save.side_effect = lambda e: e

        h.create_event(
            CreateEventCommand(
                actor_id=uuid.uuid4(),
                name="Single",
                event_type="corporate",
                event_date=date(2030, 6, 1),
            )
        )

        assert dispatcher.dispatch.call_count == 1


class TestDispatchOnMutations:
    """Domain events are recorded and dispatched for every successful mutation."""

    def test_update_dispatches_event_updated(self, handler):
        h, repo, dispatcher = handler
        planner = uuid.uuid4()
        event = _event(planner_id=planner)
        repo.get_by_id.return_value = event
        repo.save.side_effect = lambda e: e

        h.update_event(
            UpdateEventCommand(event_id=event.id, actor_id=planner, name="Updated")
        )

        dispatcher.dispatch.assert_called_once()
        dispatched_event = dispatcher.dispatch.call_args[0][0]
        assert dispatched_event.event_id == event.id

    def test_complete_dispatches_event_completed(self, handler):
        """complete_event() calls event.complete() which records EventCompleted."""
        from application.events.event.commands import CompleteEventCommand
        h, repo, dispatcher = handler
        planner = uuid.uuid4()
        event = _event(planner_id=planner)
        repo.get_by_id.return_value = event
        repo.save.side_effect = lambda e: e

        h.complete_event(CompleteEventCommand(event_id=event.id, actor_id=planner))

        dispatcher.dispatch.assert_called_once()
        dispatched_event = dispatcher.dispatch.call_args[0][0]
        assert dispatched_event.event_id == event.id

    def test_delete_dispatches_event_deleted(self, handler):
        h, repo, dispatcher = handler
        planner = uuid.uuid4()
        event = _event(planner_id=planner)
        repo.get_by_id.return_value = event
        repo.save.side_effect = lambda e: e

        h.delete_event(DeleteEventCommand(event_id=event.id, actor_id=planner))

        dispatcher.dispatch.assert_called_once()
        dispatched_event = dispatcher.dispatch.call_args[0][0]
        assert dispatched_event.event_id == event.id


class TestDispatchFailure:
    def test_dispatcher_error_propagates(self, handler):
        h, repo, dispatcher = handler
        repo.save.side_effect = lambda e: e
        dispatcher.dispatch.side_effect = RuntimeError("dispatch failed")

        with pytest.raises(RuntimeError, match="dispatch failed"):
            h.create_event(
                CreateEventCommand(
                    actor_id=uuid.uuid4(),
                    name="Dispatch Fail",
                    event_type="corporate",
                    event_date=date(2030, 6, 1),
                )
            )

        repo.save.assert_called_once()
        dispatcher.dispatch.assert_called_once()


class TestNoDispatchOnUnauthorized:
    def test_unauthorized_update_does_not_dispatch(self, handler):
        h, repo, dispatcher = handler
        owner = uuid.uuid4()
        attacker = uuid.uuid4()
        event = _event(planner_id=owner)
        repo.get_by_id.return_value = event

        with pytest.raises(AuthorizationError):
            h.update_event(
                UpdateEventCommand(event_id=event.id, actor_id=attacker, name="Hacked")
            )

        dispatcher.dispatch.assert_not_called()

    def test_unauthorized_transition_does_not_dispatch(self, handler):
        h, repo, dispatcher = handler
        owner = uuid.uuid4()
        attacker = uuid.uuid4()
        event = _event(planner_id=owner)
        repo.get_by_id.return_value = event

        with pytest.raises(AuthorizationError):
            h.transition_status(
                TransitionEventStatusCommand(
                    event_id=event.id, actor_id=attacker, target_status="active"
                )
            )

        dispatcher.dispatch.assert_not_called()

    def test_unauthorized_delete_does_not_dispatch(self, handler):
        h, repo, dispatcher = handler
        owner = uuid.uuid4()
        attacker = uuid.uuid4()
        event = _event(planner_id=owner)
        repo.get_by_id.return_value = event

        with pytest.raises(AuthorizationError):
            h.delete_event(DeleteEventCommand(event_id=event.id, actor_id=attacker))

        dispatcher.dispatch.assert_not_called()


class TestFailedCreateNoDispatch:
    def test_invalid_event_type_no_dispatch(self, handler):
        h, repo, dispatcher = handler
        with pytest.raises(InvalidEventDetails):
            h.create_event(
                CreateEventCommand(
                    actor_id=uuid.uuid4(),
                    name="Bad",
                    event_type="bogus",
                    event_date=date(2030, 1, 1),
                )
            )
        repo.save.assert_not_called()
        dispatcher.dispatch.assert_not_called()
