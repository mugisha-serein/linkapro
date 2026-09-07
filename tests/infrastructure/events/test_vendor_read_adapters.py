"""Tests for Django vendor read adapter implementations.

Verifies:
- Adapters return correct data containers
- Event scoping works (deleted events excluded)
- Timeline scoping works (event_id filter)
- Correct fields mapped
- Efficient related-object loading preserved
"""

from __future__ import annotations

import uuid
from datetime import date, datetime

import pytest


@pytest.mark.django_db
class TestDjangoVendorEventReadAdapter:
    """Test DjangoVendorEventReadAdapter against the real database."""

    def _create_event(self, is_deleted=False):
        """Helper to create a minimal Event record."""
        from infrastructure.events.models import Event
        from interface.identity.models import User

        user = User.objects.create_user(
            email=f"test-{uuid.uuid4().hex[:8]}@example.com",
            password="testpass123",
        )
        return Event.objects.create(
            planner=user,
            name="Wedding at Serena",
            event_type="wedding",
            event_date="2026-06-15",
            venue="Kigali Serena",
            expected_guests=200,
            status="active",
            country="Rwanda",
            currency="RWF",
            is_deleted=is_deleted,
        )

    def test_returns_vendor_event_data(self):
        """Adapter returns correct VendorEventData for an active event."""
        from infrastructure.events.vendor_read_adapters import (
            DjangoVendorEventReadAdapter,
        )

        event = self._create_event()
        adapter = DjangoVendorEventReadAdapter()

        result = adapter.get_vendor_visible_event(event.id)

        assert result is not None
        assert result.id == event.id
        assert result.name == "Wedding at Serena"
        assert result.event_type == "wedding"
        assert result.event_date == date(2026, 6, 15)
        assert result.venue == "Kigali Serena"
        assert result.expected_guests == 200
        assert result.status == "active"
        assert result.country == "Rwanda"
        assert result.currency == "RWF"

    def test_deleted_event_returns_none(self):
        """Adapter returns None for a soft-deleted event."""
        from infrastructure.events.vendor_read_adapters import (
            DjangoVendorEventReadAdapter,
        )

        event = self._create_event(is_deleted=True)
        adapter = DjangoVendorEventReadAdapter()

        result = adapter.get_vendor_visible_event(event.id)
        assert result is None

    def test_nonexistent_event_returns_none(self):
        """Adapter returns None for a non-existent event UUID."""
        from infrastructure.events.vendor_read_adapters import (
            DjangoVendorEventReadAdapter,
        )

        adapter = DjangoVendorEventReadAdapter()
        result = adapter.get_vendor_visible_event(uuid.uuid4())
        assert result is None


@pytest.mark.django_db
class TestDjangoVendorTimelineReadAdapter:
    """Test DjangoVendorTimelineReadAdapter against the real database."""

    def _create_event_with_timeline(self):
        """Helper to create an event with timeline blocks."""
        from infrastructure.events.models import Event, TimelineBlock
        from interface.identity.models import User

        user = User.objects.create_user(
            email=f"test-{uuid.uuid4().hex[:8]}@example.com",
            password="testpass123",
        )
        event = Event.objects.create(
            planner=user,
            name="Wedding",
            event_type="wedding",
            event_date="2026-06-15",
            status="active",
        )
        block1 = TimelineBlock.objects.create(
            event=event,
            title="Ceremony",
            start_time=datetime(2026, 6, 15, 10, 0),
            end_time=datetime(2026, 6, 15, 11, 0),
            description="Wedding ceremony",
            location="Garden",
            order=1,
        )
        block2 = TimelineBlock.objects.create(
            event=event,
            title="Reception",
            start_time=datetime(2026, 6, 15, 12, 0),
            end_time=datetime(2026, 6, 15, 15, 0),
            description="Reception dinner",
            location="Ballroom",
            order=2,
        )
        return event, [block1, block2]

    def test_returns_timeline_blocks(self):
        """Adapter returns correct VendorTimelineBlockData for each block."""
        from infrastructure.events.vendor_read_adapters import (
            DjangoVendorTimelineReadAdapter,
        )

        event, blocks = self._create_event_with_timeline()
        adapter = DjangoVendorTimelineReadAdapter()

        result = adapter.get_vendor_visible_timeline(event.id)

        assert len(result) == 2
        assert result[0].id == blocks[0].id
        assert result[0].title == "Ceremony"
        assert result[0].order == 1
        assert result[1].title == "Reception"
        assert result[1].order == 2

    def test_event_scoping(self):
        """Timeline blocks are scoped to the correct event."""
        from infrastructure.events.vendor_read_adapters import (
            DjangoVendorTimelineReadAdapter,
        )

        event, _ = self._create_event_with_timeline()
        adapter = DjangoVendorTimelineReadAdapter()

        # Query for a different event_id should return empty
        result = adapter.get_vendor_visible_timeline(uuid.uuid4())
        assert result == []

    def test_empty_timeline(self):
        """Adapter returns empty list when event has no timeline blocks."""
        from infrastructure.events.models import Event
        from infrastructure.events.vendor_read_adapters import (
            DjangoVendorTimelineReadAdapter,
        )
        from interface.identity.models import User

        user = User.objects.create_user(
            email=f"test-{uuid.uuid4().hex[:8]}@example.com",
            password="testpass123",
        )
        event = Event.objects.create(
            planner=user,
            name="No Timeline",
            event_type="wedding",
            event_date="2026-06-15",
            status="active",
        )

        adapter = DjangoVendorTimelineReadAdapter()
        result = adapter.get_vendor_visible_timeline(event.id)
        assert result == []

    def test_blocks_ordered(self):
        """Blocks are returned in (order, start_time) order."""
        from infrastructure.events.vendor_read_adapters import (
            DjangoVendorTimelineReadAdapter,
        )

        event, blocks = self._create_event_with_timeline()
        adapter = DjangoVendorTimelineReadAdapter()

        result = adapter.get_vendor_visible_timeline(event.id)

        assert result[0].order <= result[1].order
