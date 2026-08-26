"""Event aggregate — the authoritative gatekeeper for all event invariants.

No DRAFT status exists. All events are created as ACTIVE.

Lifecycle:
    ACTIVE → COMPLETED   (automatic when event_date has passed, or manual)
    ACTIVE → CANCELLED
    ACTIVE → DELETED     (soft delete)
    COMPLETED → ARCHIVED

Terminal states: CANCELLED, ARCHIVED
"""

import uuid
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal

from domain.events.event.errors import (
    EventAlreadyDeleted,
    EventInTerminalState,
    EventNotDeleted,
    InvalidEventDate,
    InvalidEventDetails,
    InvalidEventState,
    InvalidEventType,
    InvalidStatusTransition,
    UnauthorizedMutation,
)
from domain.events.event.status import (
    EventStatus,
    validate_transition,
)
from domain.events.event.value_objects import EventType
from typing import Any

from domain.events.shared.aggregate_root import AggregateRoot
from domain.events.shared.money import Money
from domain.shared.utils import utc_now

# ── Constants ──────────────────────────────────────────────────────

MAX_NAME_LENGTH = 200
MAX_VENUE_LENGTH = 300
MAX_EXPECTED_GUESTS = 100_000

_TERMINAL_STATUSES: frozenset[EventStatus] = frozenset(
    {EventStatus.ARCHIVED, EventStatus.CANCELLED}
)

# Fields that cannot be set after construction.
_IMMUTABLE_AFTER_CREATE: frozenset[str] = frozenset({"planner_id", "id"})
_LIFECYCLE_GUARDED: frozenset[str] = frozenset({"status", "is_deleted"})
_TYPE_GUARDED: frozenset[str] = frozenset({"event_type"})
_AUDIT_GUARDED: frozenset[str] = frozenset({"created_at"})
_GUARDED_FIELDS: frozenset[str] = (
    _IMMUTABLE_AFTER_CREATE | _LIFECYCLE_GUARDED | _TYPE_GUARDED | _AUDIT_GUARDED
)


# ── Domain Events ──────────────────────────────────────────────────

@dataclass(frozen=True)
class EventCreated:
    event_id: uuid.UUID
    planner_id: uuid.UUID
    occurred_at: datetime


@dataclass(frozen=True)
class EventUpdated:
    event_id: uuid.UUID
    occurred_at: datetime


@dataclass(frozen=True)
class EventCompleted:
    event_id: uuid.UUID
    occurred_at: datetime


@dataclass(frozen=True)
class EventCancelled:
    event_id: uuid.UUID
    occurred_at: datetime


@dataclass(frozen=True)
class EventDeleted:
    event_id: uuid.UUID
    occurred_at: datetime


@dataclass(frozen=True)
class EventRestored:
    event_id: uuid.UUID
    occurred_at: datetime


@dataclass(frozen=True)
class EventArchived:
    event_id: uuid.UUID
    occurred_at: datetime


@dataclass(frozen=True)
class EventCloned:
    event_id: uuid.UUID          # the NEW clone
    source_event_id: uuid.UUID   # the original
    planner_id: uuid.UUID
    occurred_at: datetime


EventBudgetInput = Money | Decimal | int | str | float


@dataclass
class Event(AggregateRoot):
    """Main event entity owned by a planner.

    All events are created as ACTIVE. No DRAFT status exists.
    """

    id: uuid.UUID
    planner_id: uuid.UUID
    name: str
    event_type: EventType
    event_date: date
    venue: str | None = None
    country: str | None = None
    currency: str | None = None
    expected_guests: int = 0
    total_budget: Money = field(default_factory=lambda: Money(0))
    created_at: datetime = field(default_factory=utc_now)
    updated_at: datetime = field(default_factory=utc_now)
    is_deleted: bool = False
    status: EventStatus = EventStatus.ACTIVE

    # ── Construction ───────────────────────────────────────────────

    def __post_init__(self) -> None:
        self._validate_planner_id(self.planner_id)
        self._validate_event_type(self.event_type)
        self.total_budget = self._coerce_money(self.total_budget)
        self._validate_name(self.name)
        self._validate_expected_guests(self.expected_guests)
        self._validate_total_budget(self.total_budget)
        if self.venue is not None:
            self._validate_venue(self.venue)
        self._validate_datetime_tz(self.created_at, "created_at")
        self._validate_datetime_tz(self.updated_at, "updated_at")
        self._validate_event_date(self.event_date)
        object.__setattr__(self, "_constructed", True)

    def __setattr__(self, name: str, value: object) -> None:
        if not getattr(self, "_constructed", False) or name not in _GUARDED_FIELDS:
            super().__setattr__(name, value)
            return
        if name in _IMMUTABLE_AFTER_CREATE:
            raise UnauthorizedMutation(
                f"Cannot directly set '{name}'. "
                "Security-sensitive fields are immutable after creation."
            )
        if name in _LIFECYCLE_GUARDED:
            raise UnauthorizedMutation(
                f"Cannot directly set '{name}'. "
                "Use the appropriate domain operation instead."
            )
        if name in _TYPE_GUARDED:
            raise UnauthorizedMutation(
                f"Cannot directly set '{name}'. "
                "Use update_details to change event type."
            )
        if name in _AUDIT_GUARDED:
            raise UnauthorizedMutation(
                f"Cannot directly set '{name}'. "
                "Audit timestamps are managed by the domain."
            )

    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        _original_setattr = Event.__setattr__
        if "__setattr__" not in cls.__dict__:
            cls.__setattr__ = _original_setattr  # type: ignore[method-assign]

    @classmethod
    def create(
        cls,
        *,
        id: uuid.UUID,
        planner_id: uuid.UUID,
        name: str,
        event_type: EventType,
        event_date: date,
        venue: str | None = None,
        country: str | None = None,
        currency: str | None = None,
        expected_guests: int = 0,
        total_budget: EventBudgetInput = Money(0),
    ) -> "Event":
        """Factory method — creates an ACTIVE event."""
        cls._validate_event_date(event_date)
        cls._validate_event_date_not_in_past(event_date)
        budget = Money(str(total_budget)) if isinstance(total_budget, float) else Money(total_budget) if not isinstance(total_budget, Money) else total_budget
        event = cls(
            id=id,
            planner_id=planner_id,
            name=name,
            event_type=event_type,
            event_date=event_date,
            venue=venue,
            country=country,
            currency=currency,
            expected_guests=expected_guests,
            total_budget=budget,
            status=EventStatus.ACTIVE,
        )
        event._record_event(
            EventCreated(
                event_id=event.id, planner_id=event.planner_id, occurred_at=utc_now()
            )
        )
        return event

    # ── Lifecycle operations ───────────────────────────────────────

    def transition_status(self, target: EventStatus) -> None:
        """Transition to a new lifecycle status."""
        self._assert_not_deleted("transition status")
        if self.status in _TERMINAL_STATUSES:
            raise EventInTerminalState(
                f"Cannot transition a {self.status.value} event. "
                "Terminal events cannot change status."
            )
        validate_transition(self.status, target)
        object.__setattr__(self, "status", target)
        self.updated_at = utc_now()

    def complete(self) -> None:
        """Transition ACTIVE → COMPLETED."""
        self.transition_status(EventStatus.COMPLETED)
        self._record_event(
            EventCompleted(event_id=self.id, occurred_at=utc_now())
        )

    def cancel(self) -> None:
        """Transition ACTIVE → CANCELLED."""
        self.transition_status(EventStatus.CANCELLED)
        self._record_event(
            EventCancelled(event_id=self.id, occurred_at=utc_now())
        )

    def archive(self) -> None:
        """Transition COMPLETED → ARCHIVED."""
        self.transition_status(EventStatus.ARCHIVED)
        self._record_event(
            EventArchived(event_id=self.id, occurred_at=utc_now())
        )

    # ── Detail mutations ───────────────────────────────────────────

    def update_details(
        self,
        name: str | None = None,
        event_type: EventType | None = None,
        event_date: date | None = None,
        venue: str | None = None,
        country: str | None = None,
        currency: str | None = None,
        expected_guests: int | None = None,
        total_budget: EventBudgetInput | None = None,
    ) -> None:
        """Apply attribute changes — rejected when terminal or deleted."""
        self._assert_not_terminal("update details")
        self._assert_not_deleted("update details")

        if name is not None:
            self._validate_name(name)
        if event_type is not None:
            self._validate_event_type(event_type)
        if event_date is not None:
            self._validate_event_date(event_date)
            self._validate_event_date_not_in_past(event_date)
        if expected_guests is not None:
            self._validate_expected_guests(expected_guests)
        if total_budget is not None:
            total_budget = self._coerce_money(total_budget)
            self._validate_total_budget(total_budget)
        if venue is not None:
            self._validate_venue(venue)

        if name is not None:
            self.name = name
        if event_type is not None:
            object.__setattr__(self, "event_type", event_type)
        if event_date is not None:
            self.event_date = event_date
        if venue is not None:
            self.venue = venue
        if country is not None:
            self.country = country
        if currency is not None:
            self.currency = currency
        if expected_guests is not None:
            self.expected_guests = expected_guests
        if total_budget is not None:
            self.total_budget = total_budget
        self.updated_at = utc_now()
        self._record_event(
            EventUpdated(event_id=self.id, occurred_at=utc_now())
        )

    def soft_delete(self) -> None:
        """Soft-delete an ACTIVE event.

        Only ACTIVE events that are not already deleted can be soft-deleted.
        """
        if self.is_deleted:
            raise EventAlreadyDeleted(f"Event '{self.name}' is already deleted.")
        if self.status != EventStatus.ACTIVE:
            raise InvalidStatusTransition(
                f"Cannot delete a {self.status.value} event. "
                "Only active events can be deleted."
            )
        object.__setattr__(self, "is_deleted", True)
        self.updated_at = utc_now()
        self._record_event(
            EventDeleted(event_id=self.id, occurred_at=utc_now())
        )

    def restore(self) -> None:
        """Restore a soft-deleted ACTIVE event."""
        if not self.is_deleted:
            raise EventNotDeleted(
                f"Event '{self.name}' is not deleted — nothing to restore."
            )
        if self.status != EventStatus.ACTIVE:
            raise InvalidStatusTransition(
                f"Cannot restore a deleted {self.status.value} event. "
                "Only deleted active events can be restored."
            )
        object.__setattr__(self, "is_deleted", False)
        self.updated_at = utc_now()
        self._record_event(
            EventRestored(event_id=self.id, occurred_at=utc_now())
        )

    @classmethod
    def clone_from(
        cls,
        source: "Event",
        *,
        new_id: uuid.UUID,
        planner_id: uuid.UUID,
        name: str | None = None,
        event_date: date | None = None,
    ) -> "Event":
        """Create a new ACTIVE Event by cloning business details from source."""
        clone_name = name or f"{source.name} (Copy)"
        clone_date = event_date or source.event_date

        cls._validate_event_date(clone_date)
        cls._validate_event_date_not_in_past(clone_date)

        clone = cls(
            id=new_id,
            planner_id=planner_id,
            name=clone_name,
            event_type=source.event_type,
            event_date=clone_date,
            venue=source.venue,
            country=source.country,
            currency=source.currency,
            expected_guests=source.expected_guests,
            total_budget=source.total_budget,
            status=EventStatus.ACTIVE,
        )
        clone._record_event(
            EventCloned(
                event_id=clone.id,
                source_event_id=source.id,
                planner_id=planner_id,
                occurred_at=utc_now(),
            )
        )
        return clone

    # ── Query helpers ──────────────────────────────────────────────

    @property
    def is_mutable(self) -> bool:
        """True if the event can be modified (not terminal, not deleted)."""
        return self.status not in _TERMINAL_STATUSES and not self.is_deleted

    def budget_utilization(self, lines: list[Any] | None = None) -> Decimal:
        if not lines:
            return Decimal(0)
        total = Decimal(0)
        for line in lines:
            if hasattr(line, "estimated_cost"):
                total += line.estimated_cost.amount
        return total

    # ── Internal guards ────────────────────────────────────────────

    def _assert_not_terminal(self, operation: str) -> None:
        if self.status in _TERMINAL_STATUSES:
            raise EventInTerminalState(
                f"Cannot {operation} a {self.status.value} event. "
                "Terminal events cannot be modified."
            )

    def _assert_not_deleted(self, operation: str) -> None:
        if self.is_deleted:
            raise InvalidEventState(
                f"Cannot {operation} a deleted event. Restore the event first."
            )

    # ── Validators ─────────────────────────────────────────────────

    @staticmethod
    def _validate_planner_id(planner_id: uuid.UUID) -> None:
        if not isinstance(planner_id, uuid.UUID):
            raise InvalidEventDetails(
                f"planner_id must be a UUID, got {type(planner_id).__name__}"
            )

    @staticmethod
    def _validate_event_type(event_type: EventType) -> None:
        if not isinstance(event_type, EventType):
            raise InvalidEventType(
                f"event_type must be a valid EventType, got {type(event_type).__name__}"
            )

    @staticmethod
    def _validate_event_date(event_date: date) -> None:
        if isinstance(event_date, datetime):
            raise InvalidEventDetails("event_date must be a date, not a datetime")
        if not isinstance(event_date, date):
            raise InvalidEventDetails(
                f"event_date must be a date, got {type(event_date).__name__}"
            )

    @staticmethod
    def _validate_event_date_not_in_past(event_date: date) -> None:
        today = utc_now().date()
        if event_date < today:
            raise InvalidEventDate(
                f"Event date {event_date.isoformat()} is in the past. "
                f"The earliest allowed date is {today.isoformat()} (today)."
            )

    @staticmethod
    def _coerce_money(amount: EventBudgetInput) -> Money:
        if isinstance(amount, float):
            return Money(str(amount))
        return Money(amount)

    @staticmethod
    def _validate_name(name: str) -> None:
        if not isinstance(name, str) or not name.strip():
            raise InvalidEventDetails("Event name must not be blank")
        if len(name) > MAX_NAME_LENGTH:
            raise InvalidEventDetails(
                f"Event name must not exceed {MAX_NAME_LENGTH} characters"
            )

    @staticmethod
    def _validate_expected_guests(expected_guests: int) -> None:
        if not isinstance(expected_guests, int):
            raise InvalidEventDetails(
                f"expected_guests must be an integer, got {type(expected_guests).__name__}"
            )
        if expected_guests < 0:
            raise InvalidEventDetails(
                "Expected guests must be greater than or equal to 0"
            )
        if expected_guests > MAX_EXPECTED_GUESTS:
            raise InvalidEventDetails(
                f"Expected guests must not exceed {MAX_EXPECTED_GUESTS}"
            )

    @staticmethod
    def _validate_total_budget(total_budget: Money) -> None:
        if total_budget < Money(0):
            raise InvalidEventDetails("Total budget must not be negative")

    @staticmethod
    def _validate_venue(venue: str) -> None:
        if len(venue) > MAX_VENUE_LENGTH:
            raise InvalidEventDetails(
                f"Venue must not exceed {MAX_VENUE_LENGTH} characters"
            )

    @staticmethod
    def _validate_datetime_tz(value: datetime, field_name: str) -> None:
        if value.tzinfo is None:
            raise InvalidEventDetails(f"{field_name} must be a timezone-aware datetime")
