"""Regression tests for EventQueryHandlers.list_my_events.

Bug context: The list_my_events handler delegates to event_repo.list_by_planner(),
which crashed on EventType('other'). After the fix (OTHER added to enum, safe
mapping in repo), verify the application layer returns correct DTOs.

These tests verify:
- list_my_events returns EventDTO instances
- list_my_events returns correct field values including OTHER event type
- list_my_events returns empty list for planner with no events
- list_my_events is scoped to actor_id (not client-supplied planner_id)
- list_my_events maps EventStatus correctly
- DTO total_budget preserves Decimal precision
- DTO contains all fields the frontend expects
"""

import uuid
from datetime import date
from unittest.mock import Mock

import pytest

from application.events.event.dtos import EventDTO
from application.events.event.query_handlers import EventQueryHandlers
from domain.events.event.entity import Event
from domain.events.event.status import EventStatus
from domain.events.event.value_objects import EventType
from domain.events.shared.money import Money


@pytest.fixture
def repos():
    event_repo = Mock(name="event_repo")
    collab_repo = Mock(name="collaborator_repo")
    collab_repo.get_by_event_and_user.return_value = None
    return event_repo, collab_repo


@pytest.fixture
def handler(repos):
    event_repo, collab_repo = repos
    return EventQueryHandlers(event_repo, collab_repo)


def _event(*, planner_id, **overrides):
    """Build a domain Event with sensible defaults."""
    defaults = {
        "id": uuid.uuid4(),
        "planner_id": planner_id,
        "name": "Test Event",
        "event_type": EventType.WEDDING,
        "event_date": date(2030, 6, 1),
        "venue": "Test Venue",
        "expected_guests": 100,
        "total_budget": Money("5000.00"),
    }
    defaults.update(overrides)
    return Event(**defaults)


# ---------------------------------------------------------------------------
# list_my_events — basic behavior
# ---------------------------------------------------------------------------


class TestListMyEventsBasic:
    def test_returns_list_of_event_dto(self, handler, repos):
        event_repo, _ = repos
        planner = uuid.uuid4()
        event_repo.list_by_planner.return_value = [
            _event(planner_id=planner),
        ]
        result = handler.list_my_events(actor_id=planner)

        assert len(result) == 1
        assert isinstance(result[0], EventDTO)

    def test_empty_list_for_planner_with_no_events(self, handler, repos):
        event_repo, _ = repos
        event_repo.list_by_planner.return_value = []

        result = handler.list_my_events(actor_id=uuid.uuid4())

        assert result == []

    def test_multiple_events_returned(self, handler, repos):
        event_repo, _ = repos
        planner = uuid.uuid4()
        event_repo.list_by_planner.return_value = [
            _event(planner_id=planner, name="Event 1"),
            _event(planner_id=planner, name="Event 2"),
            _event(planner_id=planner, name="Event 3"),
        ]

        result = handler.list_my_events(actor_id=planner)

        assert len(result) == 3


# ---------------------------------------------------------------------------
# list_my_events — scope isolation
# ---------------------------------------------------------------------------


class TestListMyEventsScope:
    def test_delegates_to_repo_with_actor_id(self, handler, repos):
        event_repo, _ = repos
        planner = uuid.uuid4()
        event_repo.list_by_planner.return_value = []

        handler.list_my_events(actor_id=planner)

        event_repo.list_by_planner.assert_called_once_with(planner)

    def test_different_actors_get_different_results(self, handler, repos):
        event_repo, _ = repos
        planner_a = uuid.uuid4()
        planner_b = uuid.uuid4()

        event_repo.list_by_planner.side_effect = lambda pid: [
            _event(planner_id=pid, name="A's Event")
        ] if pid == planner_a else []

        result_a = handler.list_my_events(actor_id=planner_a)
        result_b = handler.list_my_events(actor_id=planner_b)

        assert len(result_a) == 1
        assert result_a[0].name == "A's Event"
        assert len(result_b) == 0


# ---------------------------------------------------------------------------
# list_my_events — DTO field mapping
# ---------------------------------------------------------------------------


class TestListMyEventsDtoMapping:
    def test_event_type_other_maps_correctly(self, handler, repos):
        """Regression: OTHER event type must appear in DTO."""
        event_repo, _ = repos
        planner = uuid.uuid4()
        event_repo.list_by_planner.return_value = [
            _event(planner_id=planner, event_type=EventType.OTHER),
        ]

        result = handler.list_my_events(actor_id=planner)

        assert result[0].event_type == "other"

    def test_all_event_types_map_correctly(self, handler, repos):
        event_repo, _ = repos
        planner = uuid.uuid4()
        event_repo.list_by_planner.return_value = [
            _event(planner_id=planner, event_type=EventType.WEDDING),
            _event(planner_id=planner, event_type=EventType.TRAVEL),
            _event(planner_id=planner, event_type=EventType.CORPORATE),
            _event(planner_id=planner, event_type=EventType.OTHER),
        ]

        result = handler.list_my_events(actor_id=planner)

        types = [e.event_type for e in result]
        assert types == ["wedding", "travel", "corporate", "other"]

    def test_status_active_maps_as_default(self, handler, repos):
        """New events are ACTIVE by default — verify the DTO reflects that."""
        event_repo, _ = repos
        planner = uuid.uuid4()
        event_repo.list_by_planner.return_value = [
            _event(planner_id=planner),
        ]

        result = handler.list_my_events(actor_id=planner)

        assert result[0].status == "active"

    def test_status_active_maps_correctly(self, handler, repos):
        event_repo, _ = repos
        planner = uuid.uuid4()
        event_repo.list_by_planner.return_value = [
            _event(planner_id=planner, status=EventStatus.ACTIVE),
        ]

        result = handler.list_my_events(actor_id=planner)

        assert result[0].status == "active"

    def test_total_budget_preserves_decimal_precision(self, handler, repos):
        event_repo, _ = repos
        planner = uuid.uuid4()
        event_repo.list_by_planner.return_value = [
            _event(planner_id=planner, total_budget=Money("123456789.12")),
        ]

        result = handler.list_my_events(actor_id=planner)

        assert result[0].total_budget == "123456789.12"

    def test_dto_contains_all_required_fields(self, handler, repos):
        """Verify the DTO has every field the frontend expects."""
        event_repo, _ = repos
        planner = uuid.uuid4()
        event_repo.list_by_planner.return_value = [
            _event(planner_id=planner),
        ]

        result = handler.list_my_events(actor_id=planner)
        dto = result[0]

        expected_fields = {
            "id",
            "planner_id",
            "name",
            "event_type",
            "event_date",
            "venue",
            "country",
            "currency",
            "expected_guests",
            "total_budget",
            "status",
            "created_at",
            "updated_at",
            "vendors_count",
            "progress_percent",
        }
        actual_fields = {f.name for f in dto.__dataclass_fields__.values()}
        assert expected_fields.issubset(actual_fields)

    def test_id_is_uuid(self, handler, repos):
        event_repo, _ = repos
        planner = uuid.uuid4()
        event_id = uuid.uuid4()
        event_repo.list_by_planner.return_value = [
            _event(planner_id=planner, id=event_id),
        ]

        result = handler.list_my_events(actor_id=planner)

        assert result[0].id == event_id

    def test_planner_id_matches_actor(self, handler, repos):
        event_repo, _ = repos
        planner = uuid.uuid4()
        event_repo.list_by_planner.return_value = [
            _event(planner_id=planner),
        ]

        result = handler.list_my_events(actor_id=planner)

        assert result[0].planner_id == planner
