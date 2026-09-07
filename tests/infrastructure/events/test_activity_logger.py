"""Tests for DjangoActivityLogger infrastructure implementation.

Verifies:
- Activity record is persisted correctly
- Event ID, actor ID, action are correct
- Details metadata is persisted
"""

from __future__ import annotations

import uuid

import pytest


@pytest.mark.django_db
class TestDjangoActivityLogger:
    """Test DjangoActivityLogger against the real database."""

    def _create_event(self):
        """Helper to create a minimal Event record."""
        from infrastructure.events.models import Event
        from interface.identity.models import User

        user = User.objects.create_user(
            email=f"test-{uuid.uuid4().hex[:8]}@example.com",
            password="testpass123",
        )
        return Event.objects.create(
            planner=user,
            name="Test Event",
            event_type="wedding",
            event_date="2026-06-15",
            status="active",
        )

    def test_log_creates_activity_record(self):
        """log() creates an EventActivityLog with correct fields."""
        from infrastructure.events.activity_logger import DjangoActivityLogger

        event = self._create_event()
        logger = DjangoActivityLogger()

        logger.log(
            event_id=event.id,
            actor_id=event.planner_id,
            action="event_cloned",
            entity_type="event",
            entity_id=event.id,
            details={"source_event_id": str(uuid.uuid4())},
        )

        from infrastructure.events.models import EventActivityLog

        log_entry = EventActivityLog.objects.get(
            event_id=event.id, action="event_cloned"
        )
        assert log_entry.actor_id == event.planner_id
        assert log_entry.entity_type == "event"
        assert log_entry.entity_id == event.id
        assert "source_event_id" in log_entry.details

    def test_log_without_details(self):
        """log() works when details is omitted (defaults to empty dict)."""
        from infrastructure.events.activity_logger import DjangoActivityLogger

        event = self._create_event()
        logger = DjangoActivityLogger()

        logger.log(
            event_id=event.id,
            actor_id=event.planner_id,
            action="event_created",
        )

        from infrastructure.events.models import EventActivityLog

        log_entry = EventActivityLog.objects.get(
            event_id=event.id, action="event_created"
        )
        assert log_entry.details == {}

    def test_log_with_none_actor(self):
        """log() handles actor_id=None (system actions)."""
        from infrastructure.events.activity_logger import DjangoActivityLogger

        event = self._create_event()
        logger = DjangoActivityLogger()

        logger.log(
            event_id=event.id,
            actor_id=None,
            action="system_cleanup",
            entity_type="event",
        )

        from infrastructure.events.models import EventActivityLog

        log_entry = EventActivityLog.objects.get(
            event_id=event.id, action="system_cleanup"
        )
        assert log_entry.actor_id is None

    def test_log_persists_entity_id(self):
        """log() correctly persists entity_id."""
        from infrastructure.events.activity_logger import DjangoActivityLogger

        event = self._create_event()
        logger = DjangoActivityLogger()
        entity_id = uuid.uuid4()

        logger.log(
            event_id=event.id,
            actor_id=event.planner_id,
            action="checklist_completed",
            entity_type="checklist",
            entity_id=entity_id,
        )

        from infrastructure.events.models import EventActivityLog

        log_entry = EventActivityLog.objects.get(
            event_id=event.id, action="checklist_completed"
        )
        assert log_entry.entity_id == entity_id

    def test_log_multiple_entries(self):
        """Multiple log() calls create separate records."""
        from infrastructure.events.activity_logger import DjangoActivityLogger
        from infrastructure.events.models import EventActivityLog

        event = self._create_event()
        logger = DjangoActivityLogger()

        actions = ["event_created", "checklist_added", "budget_updated"]
        for action in actions:
            logger.log(
                event_id=event.id,
                actor_id=event.planner_id,
                action=action,
            )

        count = EventActivityLog.objects.filter(event_id=event.id).count()
        assert count == len(actions)
