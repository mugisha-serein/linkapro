"""Tests for ActivityLogPort usage in the Application layer.

Verifies that CloneEventHandler:
- Accepts the ActivityLogPort abstraction via dependency injection
- Does NOT import any Infrastructure modules
- Passes authenticated actor identity correctly
- Logs with the correct action and metadata
"""

from __future__ import annotations

import ast
import uuid
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest


PROJECT_ROOT = Path(__file__).resolve().parents[3]
APPLICATION_EVENTS_ROOT = PROJECT_ROOT / "application" / "events"


# ---------------------------------------------------------------------------
# Structural / import tests
# ---------------------------------------------------------------------------


class TestCloneHandlerActivityLogDependency:
    """CloneEventHandler must depend on ActivityLogPort, not Infrastructure."""

    def test_clone_handler_imports_activity_log_port(self):
        """clone_handlers.py imports ActivityLogPort from the Application ports module."""
        clone_file = APPLICATION_EVENTS_ROOT / "event" / "clone_handlers.py"
        source = clone_file.read_text(encoding="utf-8")
        assert "ActivityLogPort" in source
        assert "from application.events.shared.ports import" in source

    def test_clone_handler_has_no_infrastructure_imports(self):
        """clone_handlers.py must not import any infrastructure module."""
        clone_file = APPLICATION_EVENTS_ROOT / "event" / "clone_handlers.py"
        tree = ast.parse(clone_file.read_text(encoding="utf-8"), filename=str(clone_file))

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
            f"clone_handlers.py imports Infrastructure: {violations}"
        )

    def test_clone_handler_accepts_activity_logger(self):
        """CloneEventHandler.__init__ accepts an activity_logger parameter."""
        clone_file = APPLICATION_EVENTS_ROOT / "event" / "clone_handlers.py"
        source = clone_file.read_text(encoding="utf-8")
        assert "activity_logger" in source
        assert "self.activity_logger = activity_logger" in source


# ---------------------------------------------------------------------------
# Helper to build handler with mocked repos
# ---------------------------------------------------------------------------


def _build_clone_handler(*, activity_logger=None):
    """Build a CloneEventHandler with mocked repos for behavioral tests."""
    from application.events.event.clone_handlers import CloneEventHandler

    mock_event_repo = MagicMock()
    mock_checklist_repo = MagicMock()
    mock_checklist_item_repo = MagicMock()
    mock_budget_repo = MagicMock()
    mock_guest_repo = MagicMock()
    mock_timeline_repo = MagicMock()
    mock_dispatcher = MagicMock()
    mock_workspace = MagicMock()

    source_date = date(2026, 6, 15)
    new_date = date(2026, 8, 15)

    source_event = MagicMock()
    source_event.id = uuid.uuid4()
    source_event.name = "Original"
    source_event.event_date = source_date
    source_event.is_deleted = False
    source_event.planner_id = uuid.uuid4()
    source_event.pull_events.return_value = []

    mock_event_repo.get_by_id.return_value = source_event
    mock_checklist_repo.list_by_event.return_value = []
    mock_budget_repo.list_by_event.return_value = []
    mock_guest_repo.list_by_event.return_value = []
    mock_timeline_repo.list_by_event.return_value = []

    saved_event = MagicMock()
    saved_event.id = uuid.uuid4()
    saved_event.name = "Cloned"
    saved_event.event_type = "wedding"
    saved_event.event_date = new_date
    saved_event.status.value = "active"
    mock_event_repo.save.return_value = saved_event

    handler = CloneEventHandler(
        event_repo=mock_event_repo,
        checklist_repo=mock_checklist_repo,
        checklist_item_repo=mock_checklist_item_repo,
        budget_repo=mock_budget_repo,
        guest_repo=mock_guest_repo,
        timeline_repo=mock_timeline_repo,
        event_dispatcher=mock_dispatcher,
        workspace_generator=mock_workspace,
        activity_logger=activity_logger,
        unit_of_work=None,
    )

    return handler, source_event, saved_event


class _NoOpUoW:
    """Minimal no-op UoW for testing."""

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def commit(self):
        pass


# ---------------------------------------------------------------------------
# Behavioral tests — verify the handler calls the port correctly
# ---------------------------------------------------------------------------


class TestCloneHandlerLogsActivity:
    """Verify CloneEventHandler calls activity_logger.log() with correct args."""

    def test_clone_event_logs_activity(self):
        """When activity_logger is provided, clone calls log with event_cloned action."""
        from application.events.event.clone_handlers import CloneEventFullCommand

        mock_activity_logger = MagicMock()
        handler, source_event, saved_event = _build_clone_handler(
            activity_logger=mock_activity_logger
        )

        actor_id = uuid.uuid4()
        cmd = CloneEventFullCommand(
            event_id=source_event.id,
            actor_id=actor_id,
            name="Cloned Event",
        )

        handler._uow_factory = _NoOpUoW

        with patch(
            "application.events.event.clone_handlers.require_owner_for_event"
        ):
            with patch(
                "domain.events.event.entity.Event.clone_from"
            ) as mock_clone_from:
                mock_clone_from.return_value = saved_event
                handler.clone_event(cmd)

        mock_activity_logger.log.assert_called_once()
        call_kwargs = mock_activity_logger.log.call_args[1]
        assert call_kwargs["event_id"] == saved_event.id
        assert call_kwargs["actor_id"] == actor_id
        assert call_kwargs["action"] == "event_cloned"
        assert call_kwargs["entity_type"] == "event"
        assert call_kwargs["entity_id"] == saved_event.id
        assert "source_event_id" in call_kwargs["details"]
        assert "source_event_name" in call_kwargs["details"]

    def test_clone_event_gracefully_skips_when_no_activity_logger(self):
        """When activity_logger is None, clone still succeeds."""
        from application.events.event.clone_handlers import CloneEventFullCommand

        handler, source_event, saved_event = _build_clone_handler(
            activity_logger=None
        )

        handler._uow_factory = _NoOpUoW

        cmd = CloneEventFullCommand(
            event_id=source_event.id,
            actor_id=uuid.uuid4(),
        )

        with patch(
            "application.events.event.clone_handlers.require_owner_for_event"
        ):
            with patch(
                "domain.events.event.entity.Event.clone_from"
            ) as mock_clone_from:
                mock_clone_from.return_value = saved_event
                result = handler.clone_event(cmd)

        assert result["id"] == str(saved_event.id)
