import uuid
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal

from domain.events.budget.errors import NegativeBudgetAmount
from domain.events.budget.value_objects import BudgetCategory
from domain.events.shared.money import Money
from domain.shared.utils import utc_now

BudgetAmountInput = Money | Decimal | int | str | float

# ── Constants ──────────────────────────────────────────────────────

MAX_DESCRIPTION_LENGTH = 5000
MAX_NOTES_LENGTH = 5000
MAX_PER_LINE_MULTIPLIER = 10  # reject lines > 10x event total_budget

# Fields that cannot be changed after construction.
_IMMUTABLE_AFTER_CREATE: frozenset[str] = frozenset({"id", "event_id"})
_GUARDED_FIELDS: frozenset[str] = _IMMUTABLE_AFTER_CREATE


class UnauthorizedBudgetMutation(Exception):
    """Raised when a security-sensitive budget field is mutated outside allowed channels."""


@dataclass
class BudgetLine:
    """Individual budget entry."""

    id: uuid.UUID
    event_id: uuid.UUID
    category: BudgetCategory
    description: str
    estimated_cost: Money
    actual_cost: Money | None = None
    notes: str | None = None
    created_at: datetime = field(default_factory=utc_now)
    updated_at: datetime = field(default_factory=utc_now)

    def __post_init__(self) -> None:
        self._validate_description(self.description)
        self.estimated_cost = self._coerce_money(self.estimated_cost)
        if self.actual_cost is not None:
            self.actual_cost = self._coerce_money(self.actual_cost)
        self._validate_amount(self.estimated_cost, "Estimated cost")
        if self.actual_cost is not None:
            self._validate_amount(self.actual_cost, "Actual cost")
        if self.notes is not None:
            self._validate_notes(self.notes)
        object.__setattr__(self, "_constructed", True)

    def __setattr__(self, name: str, value: object) -> None:
        """Prevent direct mutation of identity fields after construction."""
        if getattr(self, "_constructed", False) and name in _GUARDED_FIELDS:
            raise UnauthorizedBudgetMutation(
                f"Cannot directly set '{name}'. Identity fields are immutable after creation."
            )
        super().__setattr__(name, value)

    def update_estimate(self, estimated_cost: BudgetAmountInput) -> None:
        amount = self._coerce_money(estimated_cost)
        self._validate_amount(amount, "Estimated cost")
        self.estimated_cost = amount
        self.updated_at = utc_now()

    def set_actual_cost(self, amount: BudgetAmountInput) -> None:
        amount = self._coerce_money(amount)
        self._validate_amount(amount, "Actual cost")
        self.actual_cost = amount
        self.updated_at = utc_now()

    def update_description(self, description: str) -> None:
        self._validate_description(description)
        self.description = description
        self.updated_at = utc_now()

    @staticmethod
    def _coerce_money(amount: BudgetAmountInput) -> Money:
        if isinstance(amount, float):
            return Money(str(amount))
        return Money(amount)

    @staticmethod
    def _validate_amount(amount: Money, label: str) -> None:
        if amount < Money(0):
            raise NegativeBudgetAmount(f"{label} must be greater than or equal to 0")

    @staticmethod
    def _validate_description(description: str) -> None:
        if not isinstance(description, str) or not description.strip():
            raise NegativeBudgetAmount("Description must not be blank")
        if len(description) > MAX_DESCRIPTION_LENGTH:
            raise NegativeBudgetAmount(
                f"Description must not exceed {MAX_DESCRIPTION_LENGTH} characters"
            )

    @staticmethod
    def _validate_notes(notes: str) -> None:
        if len(notes) > MAX_NOTES_LENGTH:
            raise NegativeBudgetAmount(
                f"Notes must not exceed {MAX_NOTES_LENGTH} characters"
            )
