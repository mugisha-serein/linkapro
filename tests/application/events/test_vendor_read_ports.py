"""Tests for vendor read port usage in the Application layer.

Verifies that CollaborationQueryHandlers:
- Accepts read port abstractions via dependency injection
- Does NOT import any Infrastructure modules
- Performs authorization through the domain CollaboratorRepository
- Maps read-model data to vendor-safe DTOs
"""

from __future__ import annotations

import ast
import uuid
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest


PROJECT_ROOT = Path(__file__).resolve().parents[3]
APPLICATION_EVENTS_ROOT = PROJECT_ROOT / "application" / "events"


# ---------------------------------------------------------------------------
# Structural / import tests
# ---------------------------------------------------------------------------


class TestCollaborationQueryHandlersNoInfrastructureImports:
    """CollaborationQueryHandlers must NOT import Infrastructure."""

    def test_no_static_infrastructure_imports(self):
        """query_handlers.py has zero static infrastructure imports."""
        file = APPLICATION_EVENTS_ROOT / "collaboration" / "query_handlers.py"
        tree = ast.parse(file.read_text(encoding="utf-8"), filename=str(file))

        violations: list[str] = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.startswith("infrastructure"):
                        violations.append(alias.name)
            elif isinstance(node, ast.ImportFrom) and node.module:
                if node.module.startswith("infrastructure"):
                    violations.append(node.module)

        assert violations == [], (
            f"collaboration/query_handlers.py imports Infrastructure: {violations}"
        )

    def test_handler_uses_read_ports(self):
        """query_handlers.py imports and uses VendorEventReadPort, VendorTimelineReadPort."""
        file = APPLICATION_EVENTS_ROOT / "collaboration" / "query_handlers.py"
        source = file.read_text(encoding="utf-8")
        assert "VendorEventReadPort" in source
        assert "VendorTimelineReadPort" in source
        assert "self.vendor_event_reader" in source
        assert "self.vendor_timeline_reader" in source

    def test_handler_has_no_lazy_infrastructure_imports(self):
        """query_handlers.py has zero lazy from-infrastructure imports."""
        file = APPLICATION_EVENTS_ROOT / "collaboration" / "query_handlers.py"
        source = file.read_text(encoding="utf-8")
        assert "from infrastructure" not in source
        assert "import infrastructure" not in source


# ---------------------------------------------------------------------------
# Behavioral tests — verify authorization + data flow
# ---------------------------------------------------------------------------


def _mock_collaborator(is_active=True, role_value="vendor"):
    """Build a mock domain Collaborator entity."""
    from domain.events.collaboration.value_objects import CollaboratorRole

    collab = MagicMock()
    collab.is_active = is_active
    collab.role = CollaboratorRole.VENDOR if role_value == "vendor" else CollaboratorRole.CO_PLANNER
    return collab


def _mock_vendor_event_data():
    """Build a mock VendorEventData."""
    from application.events.shared.ports import VendorEventData

    return VendorEventData(
        id=uuid.uuid4(),
        name="Test Event",
        event_type="wedding",
        event_date=date(2026, 6, 15),
        venue="Kigali Convention Centre",
        expected_guests=200,
        status="active",
        country="Rwanda",
        currency="RWF",
    )


def _mock_vendor_timeline_data():
    """Build a list of mock VendorTimelineBlockData."""
    from application.events.shared.ports import VendorTimelineBlockData

    return [
        VendorTimelineBlockData(
            id=uuid.uuid4(),
            title="Setup",
            start_time=datetime(2026, 6, 15, 6, 0),
            end_time=datetime(2026, 6, 15, 8, 0),
            description="Venue setup",
            location="Main Hall",
            order=1,
        ),
    ]


class TestVendorEventRead:
    """Test get_vendor_visible_event with port-based architecture."""

    def _build_handler(self, *, vendor_event_reader=None):
        from application.events.collaboration.query_handlers import (
            CollaborationQueryHandlers,
        )

        mock_collab_repo = MagicMock()
        return CollaborationQueryHandlers(
            collaborator_repo=mock_collab_repo,
            vendor_event_reader=vendor_event_reader,
        )

    def test_authorized_vendor_receives_dto(self):
        """Active vendor on the correct event gets a VendorEventDTO."""
        from application.events.collaboration.dtos import VendorEventDTO

        handler = self._build_handler(vendor_event_reader=MagicMock())
        event_id = uuid.uuid4()
        user_id = uuid.uuid4()

        handler.collaborator_repo.get_by_event_and_user.return_value = (
            _mock_collaborator(is_active=True, role_value="vendor")
        )
        handler.vendor_event_reader.get_vendor_visible_event.return_value = (
            _mock_vendor_event_data()
        )

        result = handler.get_vendor_visible_event(event_id, user_id)

        assert isinstance(result, VendorEventDTO)
        handler.collaborator_repo.get_by_event_and_user.assert_called_once_with(
            event_id, user_id
        )
        handler.vendor_event_reader.get_vendor_visible_event.assert_called_once_with(
            event_id
        )

    def test_non_vendor_rejected(self):
        """Co-planner gets None for vendor-only query."""
        handler = self._build_handler(vendor_event_reader=MagicMock())
        event_id = uuid.uuid4()
        user_id = uuid.uuid4()

        handler.collaborator_repo.get_by_event_and_user.return_value = (
            _mock_collaborator(is_active=True, role_value="co_planner")
        )

        result = handler.get_vendor_visible_event(event_id, user_id)
        assert result is None

    def test_inactive_vendor_rejected(self):
        """Removed vendor gets None."""
        handler = self._build_handler(vendor_event_reader=MagicMock())
        event_id = uuid.uuid4()
        user_id = uuid.uuid4()

        handler.collaborator_repo.get_by_event_and_user.return_value = (
            _mock_collaborator(is_active=False, role_value="vendor")
        )

        result = handler.get_vendor_visible_event(event_id, user_id)
        assert result is None

    def test_no_collaboration_rejected(self):
        """User with no collaboration gets None."""
        handler = self._build_handler(vendor_event_reader=MagicMock())
        event_id = uuid.uuid4()
        user_id = uuid.uuid4()

        handler.collaborator_repo.get_by_event_and_user.return_value = None

        result = handler.get_vendor_visible_event(event_id, user_id)
        assert result is None

    def test_event_not_found_returns_none(self):
        """If the read port returns None (event deleted/not found), get None."""
        handler = self._build_handler(vendor_event_reader=MagicMock())
        event_id = uuid.uuid4()
        user_id = uuid.uuid4()

        handler.collaborator_repo.get_by_event_and_user.return_value = (
            _mock_collaborator(is_active=True, role_value="vendor")
        )
        handler.vendor_event_reader.get_vendor_visible_event.return_value = None

        result = handler.get_vendor_visible_event(event_id, user_id)
        assert result is None

    def test_no_reader_returns_none(self):
        """If vendor_event_reader is None, gracefully return None."""
        handler = self._build_handler(vendor_event_reader=None)
        event_id = uuid.uuid4()
        user_id = uuid.uuid4()

        handler.collaborator_repo.get_by_event_and_user.return_value = (
            _mock_collaborator(is_active=True, role_value="vendor")
        )

        result = handler.get_vendor_visible_event(event_id, user_id)
        assert result is None


class TestVendorTimelineRead:
    """Test get_vendor_visible_timeline with port-based architecture."""

    def _build_handler(self, *, vendor_timeline_reader=None):
        from application.events.collaboration.query_handlers import (
            CollaborationQueryHandlers,
        )

        mock_collab_repo = MagicMock()
        return CollaborationQueryHandlers(
            collaborator_repo=mock_collab_repo,
            vendor_timeline_reader=vendor_timeline_reader,
        )

    def test_authorized_vendor_receives_dtos(self):
        """Active vendor gets a list of VendorTimelineBlockDTO."""
        from application.events.collaboration.dtos import VendorTimelineBlockDTO

        handler = self._build_handler(vendor_timeline_reader=MagicMock())
        event_id = uuid.uuid4()
        user_id = uuid.uuid4()

        handler.collaborator_repo.get_by_event_and_user.return_value = (
            _mock_collaborator(is_active=True, role_value="vendor")
        )
        handler.vendor_timeline_reader.get_vendor_visible_timeline.return_value = (
            _mock_vendor_timeline_data()
        )

        result = handler.get_vendor_visible_timeline(event_id, user_id)

        assert len(result) == 1
        assert isinstance(result[0], VendorTimelineBlockDTO)

    def test_non_vendor_rejected(self):
        """Co-planner gets empty list for vendor-only query."""
        handler = self._build_handler(vendor_timeline_reader=MagicMock())
        event_id = uuid.uuid4()
        user_id = uuid.uuid4()

        handler.collaborator_repo.get_by_event_and_user.return_value = (
            _mock_collaborator(is_active=True, role_value="co_planner")
        )

        result = handler.get_vendor_visible_timeline(event_id, user_id)
        assert result == []

    def test_inactive_vendor_rejected(self):
        """Removed vendor gets empty list."""
        handler = self._build_handler(vendor_timeline_reader=MagicMock())
        event_id = uuid.uuid4()
        user_id = uuid.uuid4()

        handler.collaborator_repo.get_by_event_and_user.return_value = (
            _mock_collaborator(is_active=False, role_value="vendor")
        )

        result = handler.get_vendor_visible_timeline(event_id, user_id)
        assert result == []

    def test_no_reader_returns_empty(self):
        """If vendor_timeline_reader is None, gracefully return empty list."""
        handler = self._build_handler(vendor_timeline_reader=None)
        event_id = uuid.uuid4()
        user_id = uuid.uuid4()

        handler.collaborator_repo.get_by_event_and_user.return_value = (
            _mock_collaborator(is_active=True, role_value="vendor")
        )

        result = handler.get_vendor_visible_timeline(event_id, user_id)
        assert result == []

    def test_empty_timeline(self):
        """Vendor with access but no timeline blocks gets empty list."""
        handler = self._build_handler(vendor_timeline_reader=MagicMock())
        event_id = uuid.uuid4()
        user_id = uuid.uuid4()

        handler.collaborator_repo.get_by_event_and_user.return_value = (
            _mock_collaborator(is_active=True, role_value="vendor")
        )
        handler.vendor_timeline_reader.get_vendor_visible_timeline.return_value = []

        result = handler.get_vendor_visible_timeline(event_id, user_id)
        assert result == []
