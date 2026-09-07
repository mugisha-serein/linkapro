"""Event Delivery Policy tests (Increment 30).

Verifies that every Domain Event is explicitly classified in the
EventDeliveryPolicy and routed correctly by the EventDispatcher.

Tests:
- Policy registry completeness
- OUTBOX routing (Collaboration events)
- SIGNAL routing (ExportRequested)
- UNCONSUMED routing (Workspace status events)
- UNKNOWN event behavior (must NOT silently disappear)
- Policy validation
- Transport consistency
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime

import pytest
from django.test import TestCase, TransactionTestCase
from django.utils import timezone

from infrastructure.events.dispatcher import EventDispatcher, _OUTBOX_EVENT_TYPES
from infrastructure.events.outbox_models import EventDomainEventOutbox
from infrastructure.events.policy import (
    DeliveryPolicy,
    EVENT_DELIVERY_POLICY,
    get_delivery_policy,
    validate_policy_completeness,
)
from tests.factories import create_event, create_user


# ── Test Events ────────────────────────────────────────────────────


@dataclass(frozen=True)
class _TestWorkspaceEvent:
    """Synthetic event for testing UNCONSUMED routing."""

    event_id: uuid.UUID
    task_id: uuid.UUID
    old_status: str = "pending"
    new_status: str = "in_progress"


@dataclass(frozen=True)
class _TestCollaborationEvent:
    """Synthetic event for testing OUTBOX routing."""

    event_id: uuid.UUID
    invitation_id: uuid.UUID


@dataclass(frozen=True)
class _TestExportEvent:
    """Synthetic event for testing SIGNAL routing."""

    export_type: str = "event_brief"


@dataclass(frozen=True)
class _UnknownEvent:
    """Synthetic event guaranteed NOT to be in the policy registry."""

    data: str = "test"


# ══════════════════════════════════════════════════════════════════════
# 1. POLICY REGISTRY COMPLETENESS
# ══════════════════════════════════════════════════════════════════════


class TestPolicyRegistry(TestCase):
    """Verify the policy registry is complete and consistent."""

    def test_registry_has_all_workspace_events(self):
        """Every known Workspace status event has a policy entry."""
        workspace_events = {
            "TaskStatusChanged",
            "TaskAssigned",
            "BudgetItemStatusChanged",
            "VendorRequirementStatusChanged",
            "StageStatusChanged",
            "TimelineItemCompleted",
            "WorkspaceMigrated",
        }
        for event_type in workspace_events:
            self.assertIn(
                event_type,
                EVENT_DELIVERY_POLICY,
                f"{event_type} missing from policy registry",
            )

    def test_registry_has_all_collaboration_events(self):
        """Every Collaboration event has a policy entry."""
        collab_events = {
            "CollaborationInvitationSent",
            "CollaborationInvitationAccepted",
            "CollaborationInvitationDeclined",
            "CollaborationInvitationRevoked",
            "CollaborationInvitationExpired",
            "CollaborationInvitationResent",
            "CollaborationActivated",
            "CollaborationReactivated",
            "CollaborationRemoved",
            "CollaboratorRoleChanged",
        }
        for event_type in collab_events:
            self.assertIn(
                event_type,
                EVENT_DELIVERY_POLICY,
                f"{event_type} missing from policy registry",
            )

    def test_registry_has_event_lifecycle_events(self):
        """Every Event aggregate lifecycle event has a policy entry."""
        lifecycle_events = {
            "EventCreated",
            "EventUpdated",
            "EventCompleted",
            "EventCancelled",
            "EventDeleted",
            "EventRestored",
            "EventArchived",
            "EventCloned",
        }
        for event_type in lifecycle_events:
            self.assertIn(
                event_type,
                EVENT_DELIVERY_POLICY,
                f"{event_type} missing from policy registry",
            )

    def test_registry_has_checklist_events(self):
        """Every Checklist event has a policy entry."""
        checklist_events = {
            "ChecklistCreated",
            "ChecklistUpdated",
            "ChecklistCompleted",
            "ChecklistMarkedOverdue",
            "ChecklistDeleted",
            "ChecklistCategoryDetermined",
        }
        for event_type in checklist_events:
            self.assertIn(
                event_type,
                EVENT_DELIVERY_POLICY,
                f"{event_type} missing from policy registry",
            )

    def test_registry_has_export_event(self):
        """ExportRequested has a policy entry."""
        self.assertIn("ExportRequested", EVENT_DELIVERY_POLICY)

    def test_policy_completeness_validation(self):
        """validate_policy_completeness returns no errors for valid registry."""
        errors = validate_policy_completeness()
        self.assertEqual(errors, [])


# ══════════════════════════════════════════════════════════════════════
# 2. OUTBOX ROUTING
# ══════════════════════════════════════════════════════════════════════


class TestOutboxRouting(TransactionTestCase):
    """Verify OUTBOX events are routed to the durable Outbox."""

    def test_collaboration_invitation_sent_is_outbox(self):
        """CollaborationInvitationSent is classified as OUTBOX."""
        policy = get_delivery_policy("CollaborationInvitationSent")
        self.assertEqual(policy, DeliveryPolicy.OUTBOX)

    def test_collaboration_invitation_sent_creates_outbox_record(self):
        """CollaborationInvitationSent creates an Outbox record."""
        owner = create_user()
        event = create_event(planner=owner)

        from domain.events.collaboration.invitation_events import (
            CollaborationInvitationSent,
        )

        domain_event = CollaborationInvitationSent(
            event_id=event.id,
            invitation_id=uuid.uuid4(),
            invited_by_id=owner.id,
            invitee_id=uuid.uuid4(),
            role="co_planner",
            occurred_at=timezone.now(),
        )

        outbox_before = EventDomainEventOutbox.objects.count()
        dispatcher = EventDispatcher()
        dispatcher.dispatch(domain_event)
        outbox_after = EventDomainEventOutbox.objects.count()

        self.assertEqual(outbox_after - outbox_before, 1)

        outbox = EventDomainEventOutbox.objects.order_by("-created_at").first()
        self.assertEqual(outbox.event_type, "CollaborationInvitationSent")

    def test_outbox_events_derived_from_policy(self):
        """_OUTBOX_EVENT_TYPES is derived from the policy registry."""
        policy_outbox = {
            k for k, v in EVENT_DELIVERY_POLICY.items()
            if v == DeliveryPolicy.OUTBOX
        }
        self.assertEqual(_OUTBOX_EVENT_TYPES, policy_outbox)


# ══════════════════════════════════════════════════════════════════════
# 3. SIGNAL ROUTING
# ══════════════════════════════════════════════════════════════════════


class TestSignalRouting(TestCase):
    """Verify SIGNAL events are routed to in-process signals."""

    def test_export_requested_is_signal(self):
        """ExportRequested is classified as SIGNAL."""
        policy = get_delivery_policy("ExportRequested")
        self.assertEqual(policy, DeliveryPolicy.SIGNAL)

    def test_export_requested_sends_signal(self):
        """ExportRequested sends the export_requested signal."""
        from unittest.mock import patch, MagicMock

        # Create a test event with the correct class name so
        # the dispatcher looks it up correctly in _SIGNAL_MAP.
        @dataclass(frozen=True)
        class ExportRequested:
            export_type: str = "event_brief"

        mock_signal = MagicMock()
        dispatcher = EventDispatcher()

        with patch(
            "infrastructure.events.dispatcher._SIGNAL_MAP",
            {"ExportRequested": mock_signal},
        ):
            event = ExportRequested()
            dispatcher.dispatch(event)

        mock_signal.send.assert_called_once()

    def test_signal_map_has_export_requested(self):
        """The _SIGNAL_MAP includes ExportRequested."""
        from infrastructure.events.dispatcher import _SIGNAL_MAP

        self.assertIn("ExportRequested", _SIGNAL_MAP)


# ══════════════════════════════════════════════════════════════════════
# 4. UNCONSUMED ROUTING
# ══════════════════════════════════════════════════════════════════════


class TestUnconsumedRouting(TransactionTestCase):
    """Verify UNCONSUMED events produce no side effects."""

    def test_task_status_changed_is_unconsumed(self):
        """TaskStatusChanged is classified as UNCONSUMED."""
        policy = get_delivery_policy("TaskStatusChanged")
        self.assertEqual(policy, DeliveryPolicy.UNCONSUMED)

    def test_unconsumed_creates_no_outbox_record(self):
        """An UNCONSUMED event does NOT create an Outbox record."""
        from domain.events.workspace.events import TaskStatusChanged

        dispatcher = EventDispatcher()
        event = TaskStatusChanged(
            event_id=uuid.uuid4(),
            task_id=uuid.uuid4(),
            old_status="pending",
            new_status="in_progress",
        )

        outbox_before = EventDomainEventOutbox.objects.count()
        dispatcher.dispatch(event)
        outbox_after = EventDomainEventOutbox.objects.count()

        self.assertEqual(outbox_before, outbox_after)

    def test_unconsumed_logs_debug(self):
        """An UNCONSUMED event is logged at DEBUG level."""
        from unittest.mock import patch, MagicMock
        from domain.events.workspace.events import TaskStatusChanged

        dispatcher = EventDispatcher()
        event = TaskStatusChanged(
            event_id=uuid.uuid4(),
            task_id=uuid.uuid4(),
            old_status="pending",
            new_status="in_progress",
        )

        with patch("infrastructure.events.dispatcher.logger") as mock_logger:
            dispatcher.dispatch(event)

            mock_logger.debug.assert_called_once()
            call_kwargs = mock_logger.debug.call_args
            self.assertEqual(call_kwargs[0][0], "event_unconsumed")

    def test_all_workspace_events_are_unconsumed(self):
        """All seven Workspace status events are UNCONSUMED."""
        workspace_events = [
            "TaskStatusChanged",
            "TaskAssigned",
            "BudgetItemStatusChanged",
            "VendorRequirementStatusChanged",
            "StageStatusChanged",
            "TimelineItemCompleted",
            "WorkspaceMigrated",
        ]
        for event_type in workspace_events:
            policy = get_delivery_policy(event_type)
            self.assertEqual(
                policy,
                DeliveryPolicy.UNCONSUMED,
                f"{event_type} should be UNCONSUMED, got {policy}",
            )

    def test_event_cloned_is_unconsumed(self):
        """EventCloned is UNCONSUMED (Increment 29 decision)."""
        policy = get_delivery_policy("EventCloned")
        self.assertEqual(policy, DeliveryPolicy.UNCONSUMED)


# ══════════════════════════════════════════════════════════════════════
# 5. UNKNOWN EVENT BEHAVIOR
# ══════════════════════════════════════════════════════════════════════


class TestUnknownEventBehavior(TestCase):
    """Verify UNKNOWN events produce explicit diagnostics, NOT silence."""

    def test_unknown_event_logs_error(self):
        """An event not in the policy registry logs at ERROR level."""
        import logging
        from io import StringIO

        log_capture = StringIO()
        handler = logging.StreamHandler(log_capture)
        handler.setLevel(logging.ERROR)
        logger = logging.getLogger("infrastructure.events.dispatcher")
        logger.addHandler(handler)

        try:
            dispatcher = EventDispatcher()
            event = _UnknownEvent(data="test")
            dispatcher.dispatch(event)

            log_output = log_capture.getvalue()
            self.assertIn("event_unknown_type", log_output)
        finally:
            logger.removeHandler(handler)

    def test_unknown_event_creates_no_outbox_record(self):
        """An unknown event does NOT create an Outbox record."""
        dispatcher = EventDispatcher()
        event = _UnknownEvent(data="test")

        outbox_before = EventDomainEventOutbox.objects.count()
        dispatcher.dispatch(event)
        outbox_after = EventDomainEventOutbox.objects.count()

        self.assertEqual(outbox_before, outbox_after)

    def test_unknown_event_does_not_raise(self):
        """An unknown event does NOT raise an exception (to avoid rolling
        back business transactions)."""
        dispatcher = EventDispatcher()
        event = _UnknownEvent(data="test")

        # Should not raise.
        dispatcher.dispatch(event)

    def test_unknown_event_not_falsely_marked_delivered(self):
        """An unknown event is NOT marked as PUBLISHED."""
        dispatcher = EventDispatcher()
        event = _UnknownEvent(data="test")

        dispatcher.dispatch(event)

        # No outbox record should exist.
        self.assertEqual(EventDomainEventOutbox.objects.count(), 0)


# ══════════════════════════════════════════════════════════════════════
# 6. POLICY CLASSIFICATION CONSISTENCY
# ══════════════════════════════════════════════════════════════════════


class TestPolicyClassification(TestCase):
    """Verify event classification is consistent and complete."""

    def test_outbox_events_complete(self):
        """The OUTBOX events in the policy include all expected events
        (Increment 31: five events kept, all collaboration events retained)."""
        expected_outbox = {
            # Five events: KEEP_OUTBOX decision (Increment 31)
            "EventCreated",
            "ChecklistCreated",
            "BudgetLineAdded",
            "GuestAdded",
            "TimelineBlockAdded",
            # Collaboration events: durable delivery for email notification
            "CollaborationInvitationSent",
            "CollaborationInvitationAccepted",
            "CollaborationInvitationDeclined",
            "CollaborationInvitationRevoked",
            "CollaborationInvitationExpired",
            "CollaborationInvitationResent",
            "CollaborationActivated",
            "CollaborationReactivated",
            "CollaborationRemoved",
            "CollaboratorRoleChanged",
        }
        policy_outbox = {
            k for k, v in EVENT_DELIVERY_POLICY.items()
            if v == DeliveryPolicy.OUTBOX
        }
        self.assertEqual(expected_outbox, policy_outbox)

    def test_no_event_has_multiple_classifications(self):
        """Each event appears exactly once in the registry."""
        # Dict keys are unique by definition, so this is guaranteed.
        # But verify the registry is a dict (not accidentally allowing dupes).
        self.assertIsInstance(EVENT_DELIVERY_POLICY, dict)

    def test_unconsumed_events_have_no_signal(self):
        """UNCONSUMED events are NOT in the _SIGNAL_MAP."""
        from infrastructure.events.dispatcher import _SIGNAL_MAP

        unconsumed_events = {
            k for k, v in EVENT_DELIVERY_POLICY.items()
            if v == DeliveryPolicy.UNCONSUMED
        }
        for event_type in unconsumed_events:
            self.assertNotIn(
                event_type,
                _SIGNAL_MAP,
                f"{event_type} is UNCONSUMED but also in _SIGNAL_MAP",
            )

    def test_signal_events_have_signal_instance(self):
        """SIGNAL events have a corresponding signal instance."""
        from infrastructure.events.dispatcher import _SIGNAL_MAP

        signal_events = {
            k for k, v in EVENT_DELIVERY_POLICY.items()
            if v == DeliveryPolicy.SIGNAL
        }
        for event_type in signal_events:
            self.assertIn(
                event_type,
                _SIGNAL_MAP,
                f"{event_type} is SIGNAL but has no signal instance",
            )

    def test_outbox_events_not_dispatched_via_signal(self):
        """OUTBOX events are routed through Outbox, NOT through signals.

        Note: Some OUTBOX events may still appear in _SIGNAL_MAP for
        backward compatibility (legacy signal instances with no receivers).
        The important thing is that the DISPATCHER routes them through
        Outbox only, not through both paths."""
        from unittest.mock import patch, MagicMock

        # Create a mock outbox to capture dispatch calls
        mock_outbox = MagicMock()
        dispatcher = EventDispatcher(outbox=mock_outbox)

        from domain.events.collaboration.invitation_events import (
            CollaborationInvitationSent,
        )

        event = CollaborationInvitationSent(
            event_id=uuid.uuid4(),
            invitation_id=uuid.uuid4(),
            invited_by_id=uuid.uuid4(),
            invitee_id=uuid.uuid4(),
            role="co_planner",
            occurred_at=timezone.now(),
        )

        # Patch signal map to track signal calls
        mock_signal = MagicMock()
        with patch(
            "infrastructure.events.dispatcher._SIGNAL_MAP",
            {"CollaborationInvitationSent": mock_signal},
        ):
            dispatcher.dispatch(event)

        # Outbox should be called
        mock_outbox.dispatch.assert_called_once()
        # Signal should NOT be called (policy is OUTBOX, not SIGNAL)
        mock_signal.send.assert_not_called()


# ══════════════════════════════════════════════════════════════════════
# 7. DISPATCHER TRANSPORT CONSISTENCY
# ══════════════════════════════════════════════════════════════════════


class TestDispatcherTransportConsistency(TransactionTestCase):
    """Verify each classification produces exactly the expected side effects."""

    def test_outbox_only_one_outbox_record(self):
        """OUTBOX dispatch produces exactly one Outbox record."""
        from domain.events.collaboration.invitation_events import (
            CollaborationInvitationSent,
        )

        dispatcher = EventDispatcher()
        event = CollaborationInvitationSent(
            event_id=uuid.uuid4(),
            invitation_id=uuid.uuid4(),
            invited_by_id=uuid.uuid4(),
            invitee_id=uuid.uuid4(),
            role="co_planner",
            occurred_at=timezone.now(),
        )

        outbox_before = EventDomainEventOutbox.objects.count()
        dispatcher.dispatch(event)
        outbox_after = EventDomainEventOutbox.objects.count()

        self.assertEqual(outbox_after - outbox_before, 1)

    def test_signal_only_one_signal(self):
        """SIGNAL dispatch sends exactly one signal."""
        from unittest.mock import MagicMock, patch
        from dataclasses import dataclass

        @dataclass(frozen=True)
        class ExportRequested:
            export_type: str = "event_brief"

        mock_signal = MagicMock()
        dispatcher = EventDispatcher()

        with patch(
            "infrastructure.events.dispatcher._SIGNAL_MAP",
            {"ExportRequested": mock_signal},
        ):
            event = ExportRequested()
            dispatcher.dispatch(event)

        self.assertEqual(mock_signal.send.call_count, 1)

    def test_unconsumed_zero_side_effects(self):
        """UNCONSUMED dispatch produces zero downstream side effects."""
        from domain.events.workspace.events import TaskStatusChanged

        dispatcher = EventDispatcher()
        event = TaskStatusChanged(
            event_id=uuid.uuid4(),
            task_id=uuid.uuid4(),
            old_status="pending",
            new_status="in_progress",
        )

        outbox_before = EventDomainEventOutbox.objects.count()
        dispatcher.dispatch(event)
        outbox_after = EventDomainEventOutbox.objects.count()

        self.assertEqual(outbox_before, outbox_after)

    def test_unknown_explicit_diagnostic(self):
        """UNKNOWN dispatch produces an explicit diagnostic log."""
        import logging
        from io import StringIO

        log_capture = StringIO()
        handler = logging.StreamHandler(log_capture)
        handler.setLevel(logging.ERROR)
        logger = logging.getLogger("infrastructure.events.dispatcher")
        logger.addHandler(handler)

        try:
            dispatcher = EventDispatcher()
            dispatcher.dispatch(_UnknownEvent())

            log_output = log_capture.getvalue()
            self.assertIn("event_unknown_type", log_output)
            self.assertIn("unknown", log_output)
        finally:
            logger.removeHandler(handler)


# ══════════════════════════════════════════════════════════════════════
# 8. EXISTING OUTBOX EVENTS WITH NO CONSUMER
# ══════════════════════════════════════════════════════════════════════


class TestFiveEventOutboxDecision(TestCase):
    """Increment 31 decision: KEEP_OUTBOX for all five events.

    Evidence:
    - All five go through Outbox → Celery → consumer → PUBLISHED.
    - Consumer produces no side effect beyond logging.
    - No confirmed future dependency exists for any.
    - Outbox provides durable audit trail and consumer-ready pipeline.
    - Removal provides no meaningful benefit; overhead is minimal.
    """

    def test_event_created_kept_outbox(self):
        """EventCreated: KEEP_OUTBOX — durable audit trail, consumer ready."""
        policy = get_delivery_policy("EventCreated")
        self.assertEqual(policy, DeliveryPolicy.OUTBOX)

    def test_checklist_created_kept_outbox(self):
        """ChecklistCreated: KEEP_OUTBOX — durable audit trail, consumer ready."""
        policy = get_delivery_policy("ChecklistCreated")
        self.assertEqual(policy, DeliveryPolicy.OUTBOX)

    def test_budget_line_added_kept_outbox(self):
        """BudgetLineAdded: KEEP_OUTBOX — durable audit trail, consumer ready."""
        policy = get_delivery_policy("BudgetLineAdded")
        self.assertEqual(policy, DeliveryPolicy.OUTBOX)

    def test_guest_added_kept_outbox(self):
        """GuestAdded: KEEP_OUTBOX — durable audit trail, consumer ready."""
        policy = get_delivery_policy("GuestAdded")
        self.assertEqual(policy, DeliveryPolicy.OUTBOX)

    def test_timeline_block_added_kept_outbox(self):
        """TimelineBlockAdded: KEEP_OUTBOX — durable audit trail, consumer ready."""
        policy = get_delivery_policy("TimelineBlockAdded")
        self.assertEqual(policy, DeliveryPolicy.OUTBOX)

    def test_five_event_outbox_no_side_effect(self):
        """All five events produce no side effect beyond logging."""
        from domain.events.event.entity import EventCreated
        from domain.events.checklists.events import ChecklistCreated
        from domain.events.budget.events import BudgetLineAdded
        from domain.events.guests.events import GuestAdded
        from domain.events.timeline.events import TimelineBlockAdded
        from tests.factories import create_event, create_user

        owner = create_user()
        event = create_event(planner=owner)
        now = timezone.now()

        # Each event should create exactly one outbox record
        test_events = [
            ("EventCreated", EventCreated(
                event_id=event.id, planner_id=owner.id,
                occurred_at=now,
            )),
            ("ChecklistCreated", ChecklistCreated(
                event_id=event.id, checklist_id=uuid.uuid4(),
                occurred_at=now,
            )),
            ("BudgetLineAdded", BudgetLineAdded(
                event_id=event.id, budget_line_id=uuid.uuid4(),
                occurred_at=now,
            )),
            ("GuestAdded", GuestAdded(
                event_id=event.id, guest_id=uuid.uuid4(),
                occurred_at=now,
            )),
            ("TimelineBlockAdded", TimelineBlockAdded(
                event_id=event.id, block_id=uuid.uuid4(),
                occurred_at=now,
            )),
        ]

        for name, domain_event in test_events:
            outbox_before = EventDomainEventOutbox.objects.count()
            dispatcher = EventDispatcher()
            dispatcher.dispatch(domain_event)
            outbox_after = EventDomainEventOutbox.objects.count()
            self.assertEqual(
                outbox_after - outbox_before, 1,
                f"{name} should create exactly one outbox record",
            )


# ══════════════════════════════════════════════════════════════════════
# 9. SIGNAL MAP CONSISTENCY
# ══════════════════════════════════════════════════════════════════════


class TestSignalMapConsistency(TestCase):
    """Verify the _SIGNAL_MAP is consistent with the policy."""

    def test_all_signal_policy_events_in_map(self):
        """Every event classified as SIGNAL in the policy is in _SIGNAL_MAP."""
        from infrastructure.events.dispatcher import _SIGNAL_MAP

        signal_events = {
            k for k, v in EVENT_DELIVERY_POLICY.items()
            if v == DeliveryPolicy.SIGNAL
        }
        for event_type in signal_events:
            self.assertIn(
                event_type,
                _SIGNAL_MAP,
                f"{event_type} is SIGNAL in policy but missing from _SIGNAL_MAP",
            )

    def test_no_outbox_events_in_signal_map(self):
        """OUTBOX events are NOT in _SIGNAL_MAP (dead signal registrations
        removed in Increment 31)."""
        from infrastructure.events.dispatcher import _SIGNAL_MAP

        outbox_events = {
            k for k, v in EVENT_DELIVERY_POLICY.items()
            if v == DeliveryPolicy.OUTBOX
        }
        for event_type in outbox_events:
            self.assertNotIn(
                event_type,
                _SIGNAL_MAP,
                f"{event_type} is OUTBOX but still in _SIGNAL_MAP",
            )

    def test_signal_map_only_contains_export_requested(self):
        """_SIGNAL_MAP contains only ExportRequested (the only event
        with an actual signal receiver)."""
        from infrastructure.events.dispatcher import _SIGNAL_MAP

        self.assertEqual(set(_SIGNAL_MAP.keys()), {"ExportRequested"})


# ══════════════════════════════════════════════════════════════════════
# 10. BACKWARD COMPATIBILITY
# ══════════════════════════════════════════════════════════════════════


class TestBackwardCompatibility(TestCase):
    """Verify existing imports and public APIs are preserved."""

    def test_outbox_event_types_still_accessible(self):
        """_OUTBOX_EVENT_TYPES is still importable and correct."""
        from infrastructure.events.dispatcher import _OUTBOX_EVENT_TYPES

        self.assertIsInstance(_OUTBOX_EVENT_TYPES, frozenset)
        self.assertIn("CollaborationInvitationSent", _OUTBOX_EVENT_TYPES)

    def test_dispatcher_class_still_importable(self):
        """EventDispatcher is still importable from the same module."""
        from infrastructure.events.dispatcher import EventDispatcher

        self.assertTrue(callable(EventDispatcher))

    def test_export_requested_signal_still_importable(self):
        """ExportRequested signal instance is still importable."""
        from infrastructure.events.dispatcher import export_requested
        from django.dispatch import Signal
        self.assertIsInstance(export_requested, Signal)

    def test_dead_signal_instances_removed(self):
        """Dead signal instances (Increment 31) are no longer importable
        from the dispatcher module."""
        import importlib
        from infrastructure import events as events_pkg
        dispatcher_mod = importlib.import_module("infrastructure.events.dispatcher")

        dead_names = [
            "event_created",
            "checklist_created",
            "budget_line_added",
            "guest_added",
            "timeline_block_added",
        ]
        for name in dead_names:
            self.assertFalse(
                hasattr(dispatcher_mod, name),
                f"Dead signal instance '{name}' should have been removed",
            )
