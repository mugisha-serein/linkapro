"""Tests for the canonical Event → EventDTO mapper.

Verifies that to_event_dto() correctly maps all fields, preserves
precision, and does not silently manufacture business state.
"""

import uuid
from datetime import UTC, date, datetime

from application.events.event.mappers import to_event_dto
from domain.events.event.entity import Event
from domain.events.event.status import EventStatus
from domain.events.event.value_objects import EventType
from domain.events.shared.money import Money


def _event(**overrides):
    defaults = {
        "id": uuid.uuid4(),
        "planner_id": uuid.uuid4(),
        "name": "Test Event",
        "event_type": EventType.WEDDING,
        "event_date": date(2026, 6, 15),
        "venue": "Kigali Arena",
        "expected_guests": 200,
        "total_budget": Money("50000.75"),
        "created_at": datetime(2026, 1, 1, 10, 0, 0, tzinfo=UTC),
        "updated_at": datetime(2026, 1, 2, 10, 0, 0, tzinfo=UTC),
    }
    defaults.update(overrides)
    return Event(**defaults)


class TestToEventDto:
    def test_maps_all_basic_fields(self):
        e = _event()
        dto = to_event_dto(e)

        assert dto.id == e.id
        assert dto.planner_id == e.planner_id
        assert dto.name == "Test Event"
        assert dto.event_type == "wedding"
        assert dto.event_date == date(2026, 6, 15)
        assert dto.venue == "Kigali Arena"
        assert dto.expected_guests == 200

    def test_status_always_reflects_domain_state(self):
        e = _event()
        dto = to_event_dto(e)
        assert dto.status == "draft"

        e.activate()
        dto = to_event_dto(e)
        assert dto.status == "active"

    def test_status_never_defaults_to_active(self):
        """Regression: mapper must not silently manufacture 'active' status."""
        e = _event()
        dto = to_event_dto(e)
        assert dto.status == e.status.value
        assert dto.status != "active" or e.status is EventStatus.ACTIVE

    def test_total_budget_preserves_decimal_precision(self):
        e = _event(total_budget=Money("123456789.12"))
        dto = to_event_dto(e)
        assert dto.total_budget == "123456789.12"
        assert isinstance(dto.total_budget, str)

    def test_zero_budget_maps_correctly(self):
        e = _event(total_budget=Money("0"))
        dto = to_event_dto(e)
        assert dto.total_budget == "0"

    def test_venue_none_maps_correctly(self):
        e = _event(venue=None)
        dto = to_event_dto(e)
        assert dto.venue is None

    def test_vendors_count_default_zero(self):
        e = _event()
        dto = to_event_dto(e)
        assert dto.vendors_count == 0

    def test_vendors_count_passed_through(self):
        e = _event()
        dto = to_event_dto(e, vendors_count=5)
        assert dto.vendors_count == 5

    def test_progress_percent_passed_through(self):
        e = _event()
        dto = to_event_dto(e, progress_percent=75.5)
        assert dto.progress_percent == 75.5

    def test_created_at_and_updated_at_preserved(self):
        now = datetime(2026, 3, 15, 12, 0, 0, tzinfo=UTC)
        e = _event(created_at=now, updated_at=now)
        dto = to_event_dto(e)
        assert dto.created_at == now
        assert dto.updated_at == now

    def test_corporate_event_type_maps_correctly(self):
        e = _event(event_type=EventType.CORPORATE)
        dto = to_event_dto(e)
        assert dto.event_type == "corporate"

    def test_travel_event_type_maps_correctly(self):
        e = _event(event_type=EventType.TRAVEL)
        dto = to_event_dto(e)
        assert dto.event_type == "travel"
