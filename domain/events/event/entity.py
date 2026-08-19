import uuid
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal

from domain.events.event.errors import InvalidEventDetails
from domain.events.event.value_objects import EventType
from domain.events.shared.aggregate_root import AggregateRoot
from domain.events.shared.money import Money
from domain.shared.utils import utc_now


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

    def __post_init__(self) -> None:
        self.total_budget = self._coerce_money(self.total_budget)
        self._validate_name(self.name)
        self._validate_expected_guests(self.expected_guests)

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
        if name is not None:
            self._validate_name(name)
        if expected_guests is not None:
            self._validate_expected_guests(expected_guests)
        if total_budget is not None:
            total_budget = self._coerce_money(total_budget)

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

    @staticmethod
    def _coerce_money(amount: EventBudgetInput) -> Money:
        if isinstance(amount, float):
            return Money(str(amount))
        return Money(amount)

    @staticmethod
    def _validate_name(name: str) -> None:
        if not isinstance(name, str) or not name.strip():
            raise InvalidEventDetails("Event name must not be blank")

    @staticmethod
    def _validate_expected_guests(expected_guests: int) -> None:
        if expected_guests < 0:
            raise InvalidEventDetails(
                "Expected guests must be greater than or equal to 0"
            )
