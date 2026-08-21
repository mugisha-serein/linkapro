import uuid
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal

from domain.events.event.errors import InvalidEventDetails
from domain.events.event.status import EventStatus, ARCHIVED, CANCELLED
from domain.events.event.value_objects import EventType
from domain.events.shared.aggregate_root import AggregateRoot
from domain.events.shared.money import Money
from domain.shared.utils import utc_now

# ── Constants ──────────────────────────────────────────────────────

MAX_NAME_LENGTH = 200
MAX_VENUE_LENGTH = 300
MAX_EXPECTED_GUESTS = 100_000

_TERMINAL_STATUSES: frozenset[EventStatus] = frozenset({ARCHIVED, CANCELLED})


@dataclass(frozen=True)
class EventCreated:
    event_id: uuid.UUID
    planner_id: uuid.UUID
    occurred_at: datetime


EventBudgetInput = Money | Decimal | int | str | float


@dataclass
class Event(AggregateRoot):
    """Main event entity owned by a planner."""

    id: uuid.UUID
    planner_id: uuid.UUID
    name: str
    event_type: EventType
    event_date: date
    venue: str | None = None
    expected_guests: int = 0
    total_budget: Money = field(default_factory=lambda: Money(0))
    created_at: datetime = field(default_factory=utc_now)
    updated_at: datetime = field(default_factory=utc_now)
    is_deleted: bool = False
    status: EventStatus = EventStatus.DRAFT

    def __post_init__(self) -> None:
        self.total_budget = self._coerce_money(self.total_budget)
        self._validate_name(self.name)
        self._validate_expected_guests(self.expected_guests)
        self._validate_total_budget(self.total_budget)
        if self.venue is not None:
            self._validate_venue(self.venue)
        self._validate_datetime_tz(self.created_at, "created_at")
        self._validate_datetime_tz(self.updated_at, "updated_at")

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
        expected_guests: int = 0,
        total_budget: EventBudgetInput = Money(0),  # noqa: B008 - Money is an immutable value object
    ) -> "Event":
        event = cls(
            id=id,
            planner_id=planner_id,
            name=name,
            event_type=event_type,
            event_date=event_date,
            venue=venue,
            expected_guests=expected_guests,
            total_budget=total_budget,
        )
        event._record_event(
            EventCreated(
                event_id=event.id, planner_id=event.planner_id, occurred_at=utc_now()
            )
        )
        return event

    def update_details(
        self,
        name: str | None = None,
        event_type: EventType | None = None,
        event_date: date | None = None,
        venue: str | None = None,
        expected_guests: int | None = None,
        total_budget: EventBudgetInput | None = None,
    ) -> None:
        """Apply attribute changes — rejected when the event is in a terminal status."""
        if self.status in _TERMINAL_STATUSES:
            raise InvalidEventDetails(
                f"Cannot update a {self.status.value} event. "
                "Only draft, active, or completed events can be modified."
            )
        if name is not None:
            self._validate_name(name)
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
            self.event_type = event_type
        if event_date is not None:
            self.event_date = event_date
        if venue is not None:
            self.venue = venue
        if expected_guests is not None:
            self.expected_guests = expected_guests
        if total_budget is not None:
            self.total_budget = total_budget
        self.updated_at = utc_now()

    def soft_delete(self) -> None:
        """Mark this event as soft-deleted."""
        self.is_deleted = True
        self.updated_at = utc_now()

    def restore(self) -> None:
        """Restore a soft-deleted event."""
        self.is_deleted = False
        self.updated_at = utc_now()

    # ── Helpers ──────────────────────────────────────────────────────

    def budget_utilization(self, lines: list) -> Decimal:
        """Return the sum of estimated costs for the given budget lines.

        Callers can compare this against ``total_budget.amount`` to surface
        overspend warnings — the domain intentionally returns a value rather
        than enforcing a hard block, because legitimate over-budget entries
        may exist.
        """
        total = Decimal("0")
        for line in lines:
            if hasattr(line, "estimated_cost"):
                total += line.estimated_cost.amount
        return total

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
            raise InvalidEventDetails(
                f"{field_name} must be a timezone-aware datetime"
            )
