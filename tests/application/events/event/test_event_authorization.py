"""Authorization boundary tests for the event application layer.

Authorization matrix:

    Use case           Owner    Co-planner    Different planner
    ─────────────────  ───────  ────────────  ─────────────────
    Create Event       ✅        N/A           ❌ cannot choose another owner
    Get Event          ✅        ✅ (read)     ❌
    List Events        ✅        N/A (scoped)  ❌
    Update Event       ✅        ✅ (write)    ❌
    Transition Event   ✅        ❌ (owner)    ❌
    Delete Event       ✅        ❌ (owner)    ❌
"""

import inspect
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
from application.events.event.dtos import EventDTO
from application.events.event.query_handlers import EventQueryHandlers
from application.events.shared.authorization import AuthorizationError
from domain.events.event.entity import Event
from domain.events.event.errors import EventNotFound
from domain.events.event.status import EventStatus
from domain.events.event.value_objects import EventType

# ── Fixtures ──────────────────────────────────────────────────


@pytest.fixture
def cmd_handlers():
    repo = Mock(name="event_repo")
    dispatcher = Mock(name="dispatcher")
    collab_repo = Mock(name="collaborator_repo")
    collab_repo.get_by_event_and_user.return_value = None
    return EventCommandHandlers(repo, dispatcher, collab_repo), repo, dispatcher, collab_repo


@pytest.fixture
def query_handlers():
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


def _co_planner_collab(event_id, user_id):
    """Create a mock active co-planner collaborator."""
    collab = Mock()
    collab.event_id = event_id
    collab.user_id = user_id
    collab.is_active = True
    from domain.events.collaboration.value_objects import CollaboratorRole
    collab.role = CollaboratorRole.CO_PLANNER
    return collab


# ══════════════════════════════════════════════════════════════
#  VULNERABILITY 1: get_event() IDOR/BOLA
# ══════════════════════════════════════════════════════════════


class TestGetEventIDOR:
    def test_owner_can_get_own_event(self, query_handlers):
        h, repo, _ = query_handlers
        planner = uuid.uuid4()
        event = _event(planner_id=planner)
        repo.get_by_id.return_value = event

        result = h.get_event(event.id, actor_id=planner)

        assert result.id == event.id
        assert result.planner_id == planner
        assert isinstance(result, EventDTO)

    def test_different_planner_cannot_get_event_by_uuid(self, query_handlers):
        h, repo, _ = query_handlers
        planner_a = uuid.uuid4()
        planner_b = uuid.uuid4()
        event_b = _event(planner_id=planner_b)
        repo.get_by_id.return_value = event_b

        with pytest.raises(AuthorizationError, match="permission"):
            h.get_event(event_b.id, actor_id=planner_a)

    def test_unauthorized_get_returns_no_data_leak(self, query_handlers):
        h, repo, _ = query_handlers
        owner = uuid.uuid4()
        attacker = uuid.uuid4()
        event = _event(planner_id=owner)
        repo.get_by_id.return_value = event

        with pytest.raises(AuthorizationError):
            h.get_event(event.id, actor_id=attacker)

    def test_nonexistent_event_raises_not_found_not_unauthorized(self, query_handlers):
        h, repo, _ = query_handlers
        repo.get_by_id.return_value = None

        with pytest.raises(EventNotFound):
            h.get_event(uuid.uuid4(), actor_id=uuid.uuid4())

    def test_unauthorized_get_does_not_return_domain_entity(self, query_handlers):
        h, repo, _ = query_handlers
        planner = uuid.uuid4()
        event = _event(planner_id=planner)
        repo.get_by_id.return_value = event

        result = h.get_event(event.id, actor_id=planner)
        assert isinstance(result, EventDTO)
        assert not isinstance(result, Event)

    def test_co_planner_can_get_event(self, query_handlers):
        """Co-planners can read events."""
        h, repo, collab_repo = query_handlers
        owner = uuid.uuid4()
        co_planner_id = uuid.uuid4()
        event = _event(planner_id=owner)
        repo.get_by_id.return_value = event
        collab_repo.get_by_event_and_user.return_value = _co_planner_collab(
            event.id, co_planner_id
        )

        result = h.get_event(event.id, actor_id=co_planner_id)
        assert isinstance(result, EventDTO)


# ══════════════════════════════════════════════════════════════
#  VULNERABILITY 2: list_my_events() cross-owner enumeration
# ══════════════════════════════════════════════════════════════


class TestListEventsIDOR:
    def test_owner_sees_own_events(self, query_handlers):
        h, repo, _ = query_handlers
        planner = uuid.uuid4()
        repo.list_by_planner.return_value = [
            _event(planner_id=planner),
            _event(planner_id=planner),
        ]

        result = h.list_my_events(actor_id=planner)

        assert len(result) == 2
        repo.list_by_planner.assert_called_once_with(planner)

    def test_different_planner_sees_only_own_events(self, query_handlers):
        h, repo, _ = query_handlers
        planner_a = uuid.uuid4()
        planner_b = uuid.uuid4()
        repo.list_by_planner.return_value = [_event(planner_id=planner_b)]

        h.list_my_events(actor_id=planner_a)

        repo.list_by_planner.assert_called_once_with(planner_a)

    def test_empty_result_set_returns_empty_list(self, query_handlers):
        h, repo, _ = query_handlers
        repo.list_by_planner.return_value = []

        result = h.list_my_events(actor_id=uuid.uuid4())

        assert result == []

    def test_list_query_has_no_planner_id_parameter(self, query_handlers):
        h, _, _ = query_handlers
        sig = inspect.signature(h.list_my_events)
        assert list(sig.parameters.keys()) == ["actor_id"]


# ══════════════════════════════════════════════════════════════
#  VULNERABILITY 3: CreateEventCommand planner_id spoofing
# ══════════════════════════════════════════════════════════════


class TestCreateEventOwnershipSpoofing:
    def test_owner_creates_event_owned_by_themselves(self, cmd_handlers):
        h, repo, _, _ = cmd_handlers
        actor = uuid.uuid4()
        repo.save.side_effect = lambda e: e

        h.create_event(
            CreateEventCommand(
                actor_id=actor,
                name="My Event",
                event_type="corporate",
                event_date=date(2030, 6, 1),
            )
        )

        saved_event = repo.save.call_args[0][0]
        assert saved_event.planner_id == actor

    def test_create_command_has_no_planner_id_field(self, cmd_handlers):
        cmd = CreateEventCommand(
            actor_id=uuid.uuid4(),
            name="Test",
            event_type="corporate",
            event_date=date(2030, 6, 1),
        )
        assert not hasattr(cmd, "planner_id")

    def test_create_event_command_is_frozen(self, cmd_handlers):
        cmd = CreateEventCommand(
            actor_id=uuid.uuid4(),
            name="Test",
            event_type="corporate",
            event_date=date(2030, 6, 1),
        )
        with pytest.raises(AttributeError):
            cmd.actor_id = uuid.uuid4()

    def test_create_event_derives_planner_from_actor_id(self, cmd_handlers):
        h, repo, _, _ = cmd_handlers
        actor = uuid.uuid4()
        repo.save.side_effect = lambda e: e

        h.create_event(
            CreateEventCommand(
                actor_id=actor,
                name="Ownership Test",
                event_type="corporate",
                event_date=date(2030, 6, 1),
            )
        )

        saved_event = repo.save.call_args[0][0]
        assert saved_event.planner_id == actor


# ══════════════════════════════════════════════════════════════
#  VULNERABILITY 4: update/transition/delete cross-owner access
# ══════════════════════════════════════════════════════════════


class TestUpdateEventAuthorization:
    def test_owner_can_update_own_event(self, cmd_handlers):
        h, repo, _, _ = cmd_handlers
        planner = uuid.uuid4()
        event = _event(planner_id=planner)
        repo.get_by_id.return_value = event
        repo.save.side_effect = lambda e: e

        result = h.update_event(
            UpdateEventCommand(event_id=event.id, actor_id=planner, name="Updated")
        )

        assert result.name == "Updated"
        repo.save.assert_called_once()

    def test_different_planner_cannot_update_event(self, cmd_handlers):
        h, repo, _, _ = cmd_handlers
        owner = uuid.uuid4()
        attacker = uuid.uuid4()
        event = _event(planner_id=owner)
        repo.get_by_id.return_value = event

        with pytest.raises(AuthorizationError, match="permission"):
            h.update_event(
                UpdateEventCommand(event_id=event.id, actor_id=attacker, name="Hacked")
            )

        repo.save.assert_not_called()

    def test_failed_update_leaves_event_unchanged(self, cmd_handlers):
        h, repo, _, _ = cmd_handlers
        owner = uuid.uuid4()
        attacker = uuid.uuid4()
        event = _event(planner_id=owner)
        original_name = event.name
        repo.get_by_id.return_value = event

        with pytest.raises(AuthorizationError):
            h.update_event(
                UpdateEventCommand(
                    event_id=event.id, actor_id=attacker, name="Hacked"
                )
            )

        assert event.name == original_name

    def test_update_rejects_nonexistent_event(self, cmd_handlers):
        h, repo, _, _ = cmd_handlers
        repo.get_by_id.return_value = None

        with pytest.raises(EventNotFound):
            h.update_event(
                UpdateEventCommand(
                    event_id=uuid.uuid4(), actor_id=uuid.uuid4(), name="X"
                )
            )


class TestTransitionStatusAuthorization:
    def test_owner_can_transition_own_event(self, cmd_handlers):
        h, repo, _, _ = cmd_handlers
        planner = uuid.uuid4()
        event = _event(planner_id=planner)
        repo.get_by_id.return_value = event
        repo.save.side_effect = lambda e: e

        h.transition_status(
            TransitionEventStatusCommand(
                event_id=event.id, actor_id=planner, target_status="completed"
            )
        )

        assert event.status is EventStatus.COMPLETED

    def test_different_planner_cannot_transition_event(self, cmd_handlers):
        h, repo, _, _ = cmd_handlers
        owner = uuid.uuid4()
        attacker = uuid.uuid4()
        event = _event(planner_id=owner)
        repo.get_by_id.return_value = event

        with pytest.raises(AuthorizationError, match="owner"):
            h.transition_status(
                TransitionEventStatusCommand(
                    event_id=event.id, actor_id=attacker, target_status="active"
                )
            )

        assert event.status is EventStatus.ACTIVE
        repo.save.assert_not_called()

    def test_failed_transition_leaves_status_unchanged(self, cmd_handlers):
        h, repo, _, _ = cmd_handlers
        owner = uuid.uuid4()
        attacker = uuid.uuid4()
        event = _event(planner_id=owner)
        repo.get_by_id.return_value = event

        with pytest.raises(AuthorizationError):
            h.transition_status(
                TransitionEventStatusCommand(
                    event_id=event.id, actor_id=attacker, target_status="completed"
                )
            )

        assert event.status is EventStatus.ACTIVE

    def test_transition_rejects_nonexistent_event(self, cmd_handlers):
        h, repo, _, _ = cmd_handlers
        repo.get_by_id.return_value = None

        with pytest.raises(EventNotFound):
            h.transition_status(
                TransitionEventStatusCommand(
                    event_id=uuid.uuid4(),
                    actor_id=uuid.uuid4(),
                    target_status="active",
                )
            )


class TestDeleteEventAuthorization:
    def test_owner_can_delete_own_event(self, cmd_handlers):
        h, repo, _, _ = cmd_handlers
        planner = uuid.uuid4()
        event = _event(planner_id=planner)
        repo.get_by_id.return_value = event
        repo.save.side_effect = lambda e: e

        h.delete_event(DeleteEventCommand(event_id=event.id, actor_id=planner))

        assert event.is_deleted is True

    def test_different_planner_cannot_delete_event(self, cmd_handlers):
        h, repo, _, _ = cmd_handlers
        owner = uuid.uuid4()
        attacker = uuid.uuid4()
        event = _event(planner_id=owner)
        repo.get_by_id.return_value = event

        with pytest.raises(AuthorizationError):
            h.delete_event(DeleteEventCommand(event_id=event.id, actor_id=attacker))

        assert event.is_deleted is False
        repo.save.assert_not_called()

    def test_failed_delete_leaves_event_intact(self, cmd_handlers):
        h, repo, _, _ = cmd_handlers
        owner = uuid.uuid4()
        attacker = uuid.uuid4()
        event = _event(planner_id=owner)
        repo.get_by_id.return_value = event

        with pytest.raises(AuthorizationError):
            h.delete_event(DeleteEventCommand(event_id=event.id, actor_id=attacker))

        assert event.is_deleted is False
        assert event.status is EventStatus.ACTIVE

    def test_delete_rejects_nonexistent_event(self, cmd_handlers):
        h, repo, _, _ = cmd_handlers
        repo.get_by_id.return_value = None

        with pytest.raises(EventNotFound):
            h.delete_event(
                DeleteEventCommand(event_id=uuid.uuid4(), actor_id=uuid.uuid4())
            )


# ══════════════════════════════════════════════════════════════
#  CO-PLANNER ACCESS — write access for co-planners
# ══════════════════════════════════════════════════════════════


class TestCoPlannerAccess:
    """Co-planners have write access for update/transition but NOT delete."""

    def test_co_planner_can_update(self, cmd_handlers):
        h, repo, _, collab_repo = cmd_handlers
        owner = uuid.uuid4()
        co_planner_id = uuid.uuid4()
        event = _event(planner_id=owner)
        repo.get_by_id.return_value = event
        repo.save.side_effect = lambda e: e
        collab_repo.get_by_event_and_user.return_value = _co_planner_collab(
            event.id, co_planner_id
        )

        result = h.update_event(
            UpdateEventCommand(
                event_id=event.id, actor_id=co_planner_id, name="Co-planner update"
            )
        )
        assert result.name == "Co-planner update"
        repo.save.assert_called_once()

    def test_co_planner_cannot_transition(self, cmd_handlers):
        """Transition is owner-only.  Co-planners cannot change lifecycle."""
        h, repo, _, collab_repo = cmd_handlers
        owner = uuid.uuid4()
        co_planner_id = uuid.uuid4()
        event = _event(planner_id=owner)
        repo.get_by_id.return_value = event
        collab_repo.get_by_event_and_user.return_value = _co_planner_collab(
            event.id, co_planner_id
        )

        with pytest.raises(AuthorizationError, match="owner"):
            h.transition_status(
                TransitionEventStatusCommand(
                    event_id=event.id, actor_id=co_planner_id, target_status="completed"
                )
            )
        assert event.status is EventStatus.ACTIVE

    def test_co_planner_cannot_delete(self, cmd_handlers):
        """Delete is owner-only."""
        h, repo, _, collab_repo = cmd_handlers
        owner = uuid.uuid4()
        co_planner_id = uuid.uuid4()
        event = _event(planner_id=owner)
        repo.get_by_id.return_value = event
        collab_repo.get_by_event_and_user.return_value = _co_planner_collab(
            event.id, co_planner_id
        )

        with pytest.raises(AuthorizationError, match="owner"):
            h.delete_event(DeleteEventCommand(event_id=event.id, actor_id=co_planner_id))
        assert event.is_deleted is False

    def test_co_planner_can_get_event(self, query_handlers):
        h, repo, collab_repo = query_handlers
        owner = uuid.uuid4()
        co_planner_id = uuid.uuid4()
        event = _event(planner_id=owner)
        repo.get_by_id.return_value = event
        collab_repo.get_by_event_and_user.return_value = _co_planner_collab(
            event.id, co_planner_id
        )

        result = h.get_event(event.id, actor_id=co_planner_id)
        assert isinstance(result, EventDTO)
