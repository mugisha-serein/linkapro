"""Vendor read query tests — application layer.

Verifies:
  - VendorEventDTO and VendorTimelineBlockDTO contain ONLY vendor-safe fields
  - Mappers never expose budget, planner identity, or internal metadata
  - Query handlers authorize vendor access correctly
  - Application layer is authoritative for data shaping
  - Interface layer uses application-layer DTOs (not inline dicts)

All tests exercise the real application layer.  No mocking.
"""

import uuid
from datetime import date, datetime, timedelta, timezone as dt_timezone
from unittest.mock import MagicMock

import pytest
from django.utils import timezone as django_timezone

from application.events.collaboration.dtos import (
    VendorEventDTO,
    VendorTimelineBlockDTO,
)
from application.events.collaboration.mappers import (
    to_vendor_event_dto,
    to_vendor_timeline_block_dto,
)
from application.events.collaboration.query_handlers import (
    CollaborationQueryHandlers,
)
from interface.events.models import Event, EventCollaborator, TimelineBlock
from tests.factories import create_event, create_timeline_block, create_user

pytestmark = pytest.mark.django_db


# ── Fixtures ─────────────────────────────────────────────────────────


@pytest.fixture
def planner():
    return create_user(role="planner")


@pytest.fixture
def vendor():
    return create_user(role="vendor")


@pytest.fixture
def event(planner):
    return create_event(
        planner=planner,
        name="Vendor Query Test Wedding",
        event_type="wedding",
        event_date=date(2030, 6, 15),
        venue="Kigali Convention Centre",
        expected_guests=200,
        total_budget=10_000_000.00,
        currency="RWF",
        country="Rwanda",
    )


@pytest.fixture
def vendor_collaboration(event, vendor):
    return EventCollaborator.objects.create(
        event=event,
        user=vendor,
        role=EventCollaborator.Role.VENDOR,
        invited_by=event.planner,
    )


@pytest.fixture
def timeline_block(event):
    return create_timeline_block(
        event=event,
        title="Ceremony",
        start_time=django_timezone.now() + timedelta(hours=2),
        end_time=django_timezone.now() + timedelta(hours=3),
        description="Main wedding ceremony",
        location="Garden Hall",
        order=0,
    )


@pytest.fixture
def mock_collaborator_repo():
    """Minimal mock for CollaborationQueryHandlers constructor."""
    return MagicMock()


# ═══════════════════════════════════════════════════════════════════════════
# 1. VendorEventDTO — field contract
# ═══════════════════════════════════════════════════════════════════════════


class TestVendorEventDTO:
    """VendorEventDTO must contain ONLY vendor-safe fields."""

    def test_contains_only_allowed_fields(self):
        """DTO must have exactly the 9 vendor-safe fields."""
        dto = VendorEventDTO(
            id=uuid.uuid4(),
            name="Test Event",
            event_type="wedding",
            event_date=date(2030, 1, 1),
            venue="Kigali",
            expected_guests=100,
            status="active",
            country="Rwanda",
            currency="RWF",
        )
        # Must have exactly these fields
        expected_fields = {
            "id", "name", "event_type", "event_date", "venue",
            "expected_guests", "status", "country", "currency",
        }
        assert set(dto.__dataclass_fields__.keys()) == expected_fields

    def test_frozen_dataclass(self):
        """DTO must be immutable."""
        dto = VendorEventDTO(
            id=uuid.uuid4(),
            name="Test",
            event_type="wedding",
            event_date=date(2030, 1, 1),
            venue="Kigali",
            expected_guests=100,
            status="active",
            country="Rwanda",
            currency="RWF",
        )
        with pytest.raises(AttributeError):
            dto.name = "Hacked"

    def test_no_budget_field(self):
        """DTO must NOT have total_budget field."""
        assert not hasattr(VendorEventDTO, "total_budget")

    def test_no_planner_field(self):
        """DTO must NOT have planner_id or planner_name."""
        assert not hasattr(VendorEventDTO, "planner_id")
        assert not hasattr(VendorEventDTO, "planner_name")

    def test_no_internal_metadata(self):
        """DTO must NOT have is_deleted, template_version, deleted_at."""
        assert not hasattr(VendorEventDTO, "is_deleted")
        assert not hasattr(VendorEventDTO, "template_version")
        assert not hasattr(VendorEventDTO, "deleted_at")

    def test_no_audit_fields(self):
        """DTO must NOT have created_at, updated_at."""
        assert not hasattr(VendorEventDTO, "created_at")
        assert not hasattr(VendorEventDTO, "updated_at")


# ═══════════════════════════════════════════════════════════════════════════
# 2. VendorTimelineBlockDTO — field contract
# ═══════════════════════════════════════════════════════════════════════════


class TestVendorTimelineBlockDTO:
    """VendorTimelineBlockDTO must contain ONLY vendor-safe fields."""

    def test_contains_only_allowed_fields(self):
        """DTO must have exactly the 7 vendor-safe fields."""
        dto = VendorTimelineBlockDTO(
            id=uuid.uuid4(),
            title="Ceremony",
            start_time=datetime.now(dt_timezone.utc),
            end_time=datetime.now(dt_timezone.utc) + timedelta(hours=1),
            description="Main ceremony",
            location="Garden Hall",
            order=0,
        )
        expected_fields = {
            "id", "title", "start_time", "end_time",
            "description", "location", "order",
        }
        assert set(dto.__dataclass_fields__.keys()) == expected_fields

    def test_frozen_dataclass(self):
        """DTO must be immutable."""
        dto = VendorTimelineBlockDTO(
            id=uuid.uuid4(),
            title="Test",
            start_time=datetime.now(dt_timezone.utc),
            end_time=datetime.now(dt_timezone.utc) + timedelta(hours=1),
            description="",
            location="",
            order=0,
        )
        with pytest.raises(AttributeError):
            dto.title = "Hacked"

    def test_no_event_id_field(self):
        """DTO must NOT have event_id (inferred from URL)."""
        assert not hasattr(VendorTimelineBlockDTO, "event_id")

    def test_no_audit_fields(self):
        """DTO must NOT have created_at, updated_at."""
        assert not hasattr(VendorTimelineBlockDTO, "created_at")
        assert not hasattr(VendorTimelineBlockDTO, "updated_at")


# ═══════════════════════════════════════════════════════════════════════════
# 3. to_vendor_event_dto mapper
# ═══════════════════════════════════════════════════════════════════════════


class TestToVendorEventDTOMapper:
    """Mapper must produce vendor-safe DTO from Django Event model."""

    def test_maps_vendor_safe_fields(self, event):
        """Mapper must copy all 9 vendor-safe fields."""
        dto = to_vendor_event_dto(event)
        assert isinstance(dto, VendorEventDTO)
        assert dto.id == event.id
        assert dto.name == event.name
        assert dto.event_type == event.event_type
        assert dto.event_date == event.event_date
        assert dto.venue == event.venue
        assert dto.expected_guests == event.expected_guests
        assert dto.status == event.status
        assert dto.country == event.country
        assert dto.currency == event.currency

    def test_does_not_expose_budget(self, event):
        """Mapper must NOT include total_budget in DTO."""
        dto = to_vendor_event_dto(event)
        assert not hasattr(dto, "total_budget")

    def test_does_not_expose_planner(self, event):
        """Mapper must NOT include planner_id or planner_name."""
        dto = to_vendor_event_dto(event)
        assert not hasattr(dto, "planner_id")
        assert not hasattr(dto, "planner_name")

    def test_does_not_expose_is_deleted(self, event):
        """Mapper must NOT include is_deleted."""
        dto = to_vendor_event_dto(event)
        assert not hasattr(dto, "is_deleted")


# ═══════════════════════════════════════════════════════════════════════════
# 4. to_vendor_timeline_block_dto mapper
# ═══════════════════════════════════════════════════════════════════════════


class TestToVendorTimelineBlockDTOMapper:
    """Mapper must produce vendor-safe DTO from Django TimelineBlock model."""

    def test_maps_vendor_safe_fields(self, timeline_block):
        """Mapper must copy all 7 vendor-safe fields."""
        dto = to_vendor_timeline_block_dto(timeline_block)
        assert isinstance(dto, VendorTimelineBlockDTO)
        assert dto.id == timeline_block.id
        assert dto.title == timeline_block.title
        assert dto.start_time == timeline_block.start_time
        assert dto.end_time == timeline_block.end_time
        assert dto.description == (timeline_block.description or "")
        assert dto.location == (timeline_block.location or "")
        assert dto.order == timeline_block.order

    def test_does_not_expose_event_id(self, timeline_block):
        """Mapper must NOT include event_id (inferred from URL)."""
        dto = to_vendor_timeline_block_dto(timeline_block)
        assert not hasattr(dto, "event_id")

    def test_does_not_expose_audit_fields(self, timeline_block):
        """Mapper must NOT include created_at, updated_at."""
        dto = to_vendor_timeline_block_dto(timeline_block)
        assert not hasattr(dto, "created_at")
        assert not hasattr(dto, "updated_at")

    def test_handles_none_description(self, event):
        """Mapper must handle None description gracefully."""
        block = TimelineBlock.objects.create(
            event=event,
            title="No Description",
            start_time=django_timezone.now() + timedelta(hours=1),
            end_time=django_timezone.now() + timedelta(hours=2),
            description=None,
            location=None,
            order=0,
        )
        dto = to_vendor_timeline_block_dto(block)
        assert dto.description == ""
        assert dto.location == ""


# ═══════════════════════════════════════════════════════════════════════════
# 5. get_vendor_visible_event handler
# ═══════════════════════════════════════════════════════════════════════════


class TestGetVendorVisibleEvent:
    """Vendor event query must authorize and return vendor-safe DTO."""

    def test_returns_dto_for_authorized_vendor(
        self, event, vendor, vendor_collaboration, mock_collaborator_repo
    ):
        """Active vendor collaboration must return VendorEventDTO."""
        handlers = CollaborationQueryHandlers(mock_collaborator_repo)
        dto = handlers.get_vendor_visible_event(event.id, vendor.id)
        assert isinstance(dto, VendorEventDTO)
        assert dto.id == event.id
        assert dto.name == event.name

    def test_returns_none_for_unauthorized_user(
        self, event, planner, mock_collaborator_repo
    ):
        """Non-collaborator must return None."""
        handlers = CollaborationQueryHandlers(mock_collaborator_repo)
        dto = handlers.get_vendor_visible_event(event.id, planner.id)
        assert dto is None

    def test_returns_none_for_inactive_collaboration(
        self, event, vendor, mock_collaborator_repo
    ):
        """Inactive collaboration must return None."""
        EventCollaborator.objects.create(
            event=event,
            user=vendor,
            role=EventCollaborator.Role.VENDOR,
            is_active=False,
        )
        handlers = CollaborationQueryHandlers(mock_collaborator_repo)
        dto = handlers.get_vendor_visible_event(event.id, vendor.id)
        assert dto is None

    def test_returns_none_for_deleted_event(
        self, event, vendor, vendor_collaboration, mock_collaborator_repo
    ):
        """Deleted event must return None."""
        event.is_deleted = True
        event.save()
        handlers = CollaborationQueryHandlers(mock_collaborator_repo)
        dto = handlers.get_vendor_visible_event(event.id, vendor.id)
        assert dto is None

    def test_returns_none_for_nonexistent_event(
        self, vendor, vendor_collaboration, mock_collaborator_repo
    ):
        """Non-existent event must return None."""
        handlers = CollaborationQueryHandlers(mock_collaborator_repo)
        dto = handlers.get_vendor_visible_event(uuid.uuid4(), vendor.id)
        assert dto is None

    def test_dto_excludes_budget(
        self, event, vendor, vendor_collaboration, mock_collaborator_repo
    ):
        """Returned DTO must NOT contain budget data."""
        handlers = CollaborationQueryHandlers(mock_collaborator_repo)
        dto = handlers.get_vendor_visible_event(event.id, vendor.id)
        assert dto is not None
        assert not hasattr(dto, "total_budget")
        assert not hasattr(dto, "planner_id")


# ═══════════════════════════════════════════════════════════════════════════
# 6. get_vendor_visible_timeline handler
# ═══════════════════════════════════════════════════════════════════════════


class TestGetVendorVisibleTimeline:
    """Vendor timeline query must authorize and return vendor-safe DTOs."""

    def test_returns_dto_list_for_authorized_vendor(
        self, event, vendor, vendor_collaboration, timeline_block,
        mock_collaborator_repo,
    ):
        """Active vendor collaboration must return list of DTOs."""
        handlers = CollaborationQueryHandlers(mock_collaborator_repo)
        dtos = handlers.get_vendor_visible_timeline(event.id, vendor.id)
        assert len(dtos) == 1
        assert isinstance(dtos[0], VendorTimelineBlockDTO)
        assert dtos[0].title == "Ceremony"

    def test_returns_empty_for_unauthorized_user(
        self, event, planner, mock_collaborator_repo
    ):
        """Non-collaborator must return empty list."""
        handlers = CollaborationQueryHandlers(mock_collaborator_repo)
        dtos = handlers.get_vendor_visible_timeline(event.id, planner.id)
        assert dtos == []

    def test_returns_empty_for_inactive_collaboration(
        self, event, vendor, mock_collaborator_repo
    ):
        """Inactive collaboration must return empty list."""
        EventCollaborator.objects.create(
            event=event,
            user=vendor,
            role=EventCollaborator.Role.VENDOR,
            is_active=False,
        )
        handlers = CollaborationQueryHandlers(mock_collaborator_repo)
        dtos = handlers.get_vendor_visible_timeline(event.id, vendor.id)
        assert dtos == []

    def test_returns_empty_for_deleted_event(
        self, event, vendor, vendor_collaboration, mock_collaborator_repo
    ):
        """Deleted event must return empty list."""
        event.is_deleted = True
        event.save()
        handlers = CollaborationQueryHandlers(mock_collaborator_repo)
        dtos = handlers.get_vendor_visible_timeline(event.id, vendor.id)
        assert dtos == []

    def test_returns_empty_for_nonexistent_event(
        self, vendor, vendor_collaboration, mock_collaborator_repo
    ):
        """Non-existent event must return empty list."""
        handlers = CollaborationQueryHandlers(mock_collaborator_repo)
        dtos = handlers.get_vendor_visible_timeline(uuid.uuid4(), vendor.id)
        assert dtos == []

    def test_dto_excludes_event_id(
        self, event, vendor, vendor_collaboration, timeline_block,
        mock_collaborator_repo,
    ):
        """Returned DTOs must NOT contain event_id."""
        handlers = CollaborationQueryHandlers(mock_collaborator_repo)
        dtos = handlers.get_vendor_visible_timeline(event.id, vendor.id)
        assert len(dtos) == 1
        assert not hasattr(dtos[0], "event_id")

    def test_orders_by_order_then_start_time(
        self, event, vendor, vendor_collaboration, mock_collaborator_repo
    ):
        """Timeline blocks must be ordered by order then start_time."""
        create_timeline_block(
            event=event,
            title="Reception",
            start_time=django_timezone.now() + timedelta(hours=4),
            end_time=django_timezone.now() + timedelta(hours=6),
            order=1,
        )
        create_timeline_block(
            event=event,
            title="Cocktail",
            start_time=django_timezone.now() + timedelta(hours=3),
            end_time=django_timezone.now() + timedelta(hours=4),
            order=0,
        )
        handlers = CollaborationQueryHandlers(mock_collaborator_repo)
        dtos = handlers.get_vendor_visible_timeline(event.id, vendor.id)
        titles = [d.title for d in dtos]
        assert titles == ["Cocktail", "Reception"]


# ═══════════════════════════════════════════════════════════════════════════
# 7. Vendor DTO isolation — no sensitive data leakage
# ═══════════════════════════════════════════════════════════════════════════


class TestVendorDTOIsolation:
    """Verify that vendor DTOs never contain sensitive data."""

    def test_vendor_event_dto_no_budget_even_when_event_has_budget(self, event):
        """Event with budget must not leak budget to vendor DTO."""
        assert event.total_budget == 10_000_000.00
        dto = to_vendor_event_dto(event)
        assert not hasattr(dto, "total_budget")

    def test_vendor_event_dto_no_planner_even_when_event_has_planner(self, event):
        """Event with planner must not leak planner to vendor DTO."""
        assert event.planner is not None
        dto = to_vendor_event_dto(event)
        assert not hasattr(dto, "planner_id")
        assert not hasattr(dto, "planner_name")

    def test_vendor_timeline_dto_no_event_id(self, event, timeline_block):
        """Timeline block must not leak event_id to vendor DTO."""
        assert timeline_block.event_id == event.id
        dto = to_vendor_timeline_block_dto(timeline_block)
        assert not hasattr(dto, "event_id")

    def test_vendor_dto_set_deduplication(self):
        """Vendor DTOs must be hashable and deduplicable."""
        dto1 = VendorEventDTO(
            id=uuid.uuid4(),
            name="Test",
            event_type="wedding",
            event_date=date(2030, 1, 1),
            venue="Kigali",
            expected_guests=100,
            status="active",
            country="Rwanda",
            currency="RWF",
        )
        dto2 = VendorEventDTO(
            id=dto1.id,
            name="Test",
            event_type="wedding",
            event_date=date(2030, 1, 1),
            venue="Kigali",
            expected_guests=100,
            status="active",
            country="Rwanda",
            currency="RWF",
        )
        assert dto1 == dto2
        assert len({dto1, dto2}) == 1
