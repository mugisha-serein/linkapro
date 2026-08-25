"""Tests for Event security bypass attempts.

Responsibility: Prove that the Event aggregate enforces all invariants even
when callers attempt to bypass protections through direct mutation, invalid
types, or mass-assignment-style attacks. Each test represents a specific
attack vector and proves the domain blocks it.

Note on object.__setattr__: The domain uses object.__setattr__ internally
(e.g., in transition_status, soft_delete, update_details) to set guarded
fields through sanctioned paths. This is by design — the protection is that
direct assignment through __setattr__ is blocked for unguarded callers, while
domain operations that have already validated preconditions use the internal
bypass intentionally.
"""

import uuid
from datetime import UTC, date, datetime

import pytest

from domain.events.event.entity import Event
from domain.events.event.errors import (
    EventAlreadyDeleted,
    EventInTerminalState,
    InvalidEventDetails,
    InvalidEventState,
    InvalidEventType,
    InvalidStatusTransition,
    UnauthorizedMutation,
)
from domain.events.event.status import EventStatus
from domain.events.event.value_objects import EventType
from domain.events.shared.money import Money

from .conftest import make_event


class TestPlannerIdImmutability:
    """planner_id must be immutable after creation in all contexts."""

    def test_direct_set_raises_unauthorized_mutation(self) -> None:
        event = make_event()
        with pytest.raises(UnauthorizedMutation):
            event.planner_id = uuid.uuid4()

    def test_planner_id_unchanged_after_failed_set(self) -> None:
        event = make_event()
        original = event.planner_id
        with pytest.raises(UnauthorizedMutation):
            event.planner_id = uuid.uuid4()
        assert event.planner_id == original


class TestStatusDirectMutationBlocked:
    """Direct assignment to status must be blocked by __setattr__."""

    def test_direct_status_assignment_raises(self) -> None:
        event = make_event()
        with pytest.raises(UnauthorizedMutation):
            event.status = EventStatus.ACTIVE

    def test_status_unchanged_after_failed_direct_set(self) -> None:
        event = make_event()
        original = event.status
        with pytest.raises(UnauthorizedMutation):
            event.status = EventStatus.CANCELLED
        assert event.status == original


class TestIsDeletedDirectMutationBlocked:
    """Direct assignment to is_deleted must be blocked."""

    def test_direct_is_deleted_assignment_raises(self) -> None:
        event = make_event()
        with pytest.raises(UnauthorizedMutation):
            event.is_deleted = True

    def test_is_deleted_unchanged_after_failed_set(self) -> None:
        event = make_event()
        original = event.is_deleted
        with pytest.raises(UnauthorizedMutation):
            event.is_deleted = True
        assert event.is_deleted == original


class TestEventTypeDirectMutationBlocked:
    """Direct assignment to event_type must be blocked."""

    def test_direct_event_type_assignment_raises(self) -> None:
        event = make_event()
        with pytest.raises(UnauthorizedMutation):
            event.event_type = EventType.CORPORATE

    def test_event_type_unchanged_after_failed_set(self) -> None:
        event = make_event()
        original = event.event_type
        with pytest.raises(UnauthorizedMutation):
            event.event_type = EventType.CORPORATE
        assert event.event_type == original


class TestCreatedAtDirectMutationBlocked:
    """Direct assignment to created_at must be blocked."""

    def test_direct_created_at_assignment_raises(self) -> None:
        event = make_event()
        with pytest.raises(UnauthorizedMutation):
            event.created_at = None


class TestInvalidEventTypeRejection:
    """Invalid, custom, or unknown event types must never enter the domain."""

    def test_arbitrary_string_type_rejected(self) -> None:
        with pytest.raises(InvalidEventType):
            Event.create(
                id=uuid.uuid4(),
                planner_id=uuid.uuid4(),
                name="Test",
                event_type="birthday_party",  # type: ignore[arg-type]
                event_date=date(2030, 6, 15),
            )

    def test_empty_string_type_rejected(self) -> None:
        with pytest.raises(InvalidEventType):
            Event.create(
                id=uuid.uuid4(),
                planner_id=uuid.uuid4(),
                name="Test",
                event_type="",  # type: ignore[arg-type]
                event_date=date(2030, 6, 15),
            )

    def test_none_type_rejected(self) -> None:
        with pytest.raises(InvalidEventType):
            Event.create(
                id=uuid.uuid4(),
                planner_id=uuid.uuid4(),
                name="Test",
                event_type=None,  # type: ignore[arg-type]
                event_date=date(2030, 6, 15),
            )

    def test_numeric_type_rejected(self) -> None:
        with pytest.raises(InvalidEventType):
            Event.create(
                id=uuid.uuid4(),
                planner_id=uuid.uuid4(),
                name="Test",
                event_type=123,  # type: ignore[arg-type]
                event_date=date(2030, 6, 15),
            )

    def test_case_sensitive_rejected(self) -> None:
        with pytest.raises(InvalidEventType):
            Event.create(
                id=uuid.uuid4(),
                planner_id=uuid.uuid4(),
                name="Test",
                event_type="Wedding",  # type: ignore[arg-type]
                event_date=date(2030, 6, 15),
            )

    def test_invalid_type_does_not_create_event(self) -> None:
        """Verify no partial Event is created when type is invalid."""
        with pytest.raises(InvalidEventType):
            Event.create(
                id=uuid.uuid4(),
                planner_id=uuid.uuid4(),
                name="Test",
                event_type="custom",  # type: ignore[arg-type]
                event_date=date(2030, 6, 15),
            )


class TestMassAssignmentAttacks:
    """Attempting to set multiple protected fields at once must fail."""

    def test_mass_assignment_via_constructor_invalid_type(self) -> None:
        """Directly constructing with invalid event_type must fail."""
        with pytest.raises(InvalidEventType):
            Event(
                id=uuid.uuid4(),
                planner_id=uuid.uuid4(),
                name="Test",
                event_type="bogus",  # type: ignore[arg-type]
                event_date=date(2030, 6, 15),
                status=EventStatus.ACTIVE,
                is_deleted=True,
                total_budget=Money("99999"),
                expected_guests=1,
            )

    def test_update_details_does_not_allow_planner_id_change(self) -> None:
        """update_details should not allow changing planner_id."""
        event = make_event()
        original_planner = event.planner_id
        with pytest.raises(TypeError):
            event.update_details(planner_id=uuid.uuid4())
        assert event.planner_id == original_planner

    def test_update_details_does_not_allow_status_change(self) -> None:
        """update_details should not allow changing status."""
        event = make_event()
        original_status = event.status
        with pytest.raises(TypeError):
            event.update_details(status=EventStatus.ACTIVE)
        assert event.status == original_status


class TestArchivedEventMutationBlocked:
    """Archived events are terminal and must not allow mutations."""

    def test_update_details_on_archived_event_blocked(self) -> None:
        event = make_event()
        event.transition_status(EventStatus.ACTIVE)
        event.transition_status(EventStatus.COMPLETED)
        event.transition_status(EventStatus.ARCHIVED)
        with pytest.raises(EventInTerminalState, match="archived"):
            event.update_details(name="New Name")

    def test_transition_status_on_archived_event_blocked(self) -> None:
        event = make_event()
        event.transition_status(EventStatus.ACTIVE)
        event.transition_status(EventStatus.COMPLETED)
        event.transition_status(EventStatus.ARCHIVED)
        with pytest.raises(EventInTerminalState, match="archived"):
            event.transition_status(EventStatus.ACTIVE)

    def test_soft_delete_on_archived_event_blocked(self) -> None:
        event = make_event()
        event.transition_status(EventStatus.ACTIVE)
        event.transition_status(EventStatus.COMPLETED)
        event.transition_status(EventStatus.ARCHIVED)
        with pytest.raises(InvalidStatusTransition):
            event.soft_delete()


class TestCancelledEventMutationBlocked:
    """Cancelled events are terminal and must not allow update_details."""

    def test_update_details_on_cancelled_event_blocked(self) -> None:
        event = make_event()
        event.cancel()  # DRAFT → CANCELLED
        with pytest.raises(EventInTerminalState, match="cancelled"):
            event.update_details(name="New Name")


class TestCompletedEventTransitionAllowed:
    """Completed events can transition to archived. Completed events
    are not terminal but are read-only (no edits allowed)."""

    def test_completed_event_can_be_archived(self) -> None:
        event = make_event()
        event.transition_status(EventStatus.ACTIVE)
        event.transition_status(EventStatus.COMPLETED)
        event.transition_status(EventStatus.ARCHIVED)
        assert event.status is EventStatus.ARCHIVED

    def test_completed_event_cannot_be_cancelled(self) -> None:
        """COMPLETED → CANCELLED is NOT allowed. Only COMPLETED → ARCHIVED."""
        from domain.events.event.status import InvalidStatusTransition
        event = make_event()
        event.transition_status(EventStatus.ACTIVE)
        event.transition_status(EventStatus.COMPLETED)
        with pytest.raises(InvalidStatusTransition):
            event.transition_status(EventStatus.CANCELLED)

    def test_completed_event_allows_update_details(self) -> None:
        """COMPLETED events allow update_details (they are not terminal,
        but only allow transitioning to archived)."""
        event = make_event()
        event.transition_status(EventStatus.ACTIVE)
        event.transition_status(EventStatus.COMPLETED)
        # update_details should work on completed events since they
        # can still transition to archived
        event.update_details(name="Updated After Complete")
        assert event.name == "Updated After Complete"


class TestDeletedEventMutationBlocked:
    """Deleted events must not allow any mutations or transitions."""

    def test_update_details_on_deleted_event_blocked(self) -> None:
        event = make_event()
        event.soft_delete()
        with pytest.raises(InvalidEventState, match="deleted"):
            event.update_details(name="New Name")

    def test_transition_status_on_deleted_event_blocked(self) -> None:
        event = make_event()
        event.soft_delete()
        with pytest.raises(InvalidEventState, match="deleted"):
            event.transition_status(EventStatus.ACTIVE)

    def test_soft_delete_on_deleted_event_blocked(self) -> None:
        event = make_event()
        event.soft_delete()
        with pytest.raises(EventAlreadyDeleted):
            event.soft_delete()


class TestIsMutableAccuracy:
    """isMutable must return True only for mutable aggregate states.

    Terminal states (ARCHIVED, CANCELLED) and deleted events are not mutable.
    COMPLETED is NOT terminal — it can still transition to archived or cancelled.
    """

    def test_draft_event_is_mutable(self) -> None:
        event = make_event()
        assert event.is_mutable is True

    def test_active_event_is_mutable(self) -> None:
        event = make_event()
        event.transition_status(EventStatus.ACTIVE)
        assert event.is_mutable is True

    def test_completed_event_is_mutable(self) -> None:
        """COMPLETED is not terminal — it can be archived or cancelled."""
        event = make_event()
        event.transition_status(EventStatus.ACTIVE)
        event.transition_status(EventStatus.COMPLETED)
        assert event.is_mutable is True

    def test_cancelled_event_is_not_mutable(self) -> None:
        event = make_event()
        event.cancel()  # DRAFT → CANCELLED
        assert event.is_mutable is False

    def test_archived_event_is_not_mutable(self) -> None:
        event = make_event()
        event.transition_status(EventStatus.ACTIVE)
        event.transition_status(EventStatus.COMPLETED)
        event.transition_status(EventStatus.ARCHIVED)
        assert event.is_mutable is False

    def test_deleted_event_is_not_mutable(self) -> None:
        event = make_event()
        event.soft_delete()
        assert event.is_mutable is False


class TestBoundaryBudgetSecurity:
    """Ensure budget security at boundaries."""

    def test_negative_budget_blocked_via_update(self) -> None:
        event = make_event()
        with pytest.raises(
            InvalidEventDetails,
            match="Budget cannot be negative|Total budget must not be negative",
        ):
            event.update_details(total_budget=Money("-0.01"))
        assert event.total_budget == Money(0)

    def test_zero_budget_allowed(self) -> None:
        event = make_event()
        event.update_details(total_budget=Money(0))
        assert event.total_budget == Money(0)

    def test_very_large_budget_allowed(self) -> None:
        event = make_event()
        event.update_details(total_budget=Money("999999999999.99"))
        assert event.total_budget == Money("999999999999.99")


class TestRegressionDatetimeRejection:
    """Regression: datetime must not pass isinstance(value, date) check."""

    def test_datetime_object_rejected_for_event_date(self) -> None:
        with pytest.raises(InvalidEventDetails, match="event_date must be a date"):
            Event.create(
                id=uuid.uuid4(),
                planner_id=uuid.uuid4(),
                name="Test",
                event_type=EventType.WEDDING,
                event_date=datetime(2026, 6, 15, 14, 30, tzinfo=UTC),
            )


class TestRegressionDeletedEventTransition:
    """Regression: deleted events must not be able to transition status."""

    def test_deleted_event_cannot_transition_to_active(self) -> None:
        event = make_event()
        event.soft_delete()
        with pytest.raises(InvalidEventState, match="deleted"):
            event.transition_status(EventStatus.ACTIVE)

    def test_deleted_event_cannot_transition_to_cancelled(self) -> None:
        event = make_event()
        event.soft_delete()
        with pytest.raises(InvalidEventState, match="deleted"):
            event.transition_status(EventStatus.CANCELLED)


class TestGuardedFieldAtomicity:
    """Failed operations must leave the aggregate completely unchanged."""

    def test_failed_name_validation_preserves_name(self) -> None:
        event = make_event(name="Valid Name")
        with pytest.raises(InvalidEventDetails):
            event.update_details(name="  ")
        assert event.name == "Valid Name"

    def test_failed_guests_validation_preserves_guests(self) -> None:
        event = make_event(expected_guests=100)
        with pytest.raises(InvalidEventDetails):
            event.update_details(expected_guests=-1)
        assert event.expected_guests == 100

    def test_failed_budget_validation_preserves_budget(self) -> None:
        event = make_event(total_budget=Money("5000"))
        with pytest.raises(InvalidEventDetails):
            event.update_details(total_budget=Money("-1"))
        assert event.total_budget == Money("5000")

    def test_failed_combined_validation_preserves_all_fields(self) -> None:
        """When multiple invalid fields are passed, ALL original values are preserved."""
        event = make_event(
            name="Original", expected_guests=50, total_budget=Money("1000")
        )
        with pytest.raises(InvalidEventDetails):
            event.update_details(
                name="  ", expected_guests=-1, total_budget=Money("-1")
            )
        assert event.name == "Original"
        assert event.expected_guests == 50
        assert event.total_budget == Money("1000")
