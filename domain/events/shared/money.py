from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Union

MoneyInput = Union["Money", Decimal, int, str]

# Maximum decimal places for monetary values (e.g., cents).
MAX_DECIMAL_PLACES = 4

# Maximum allowed magnitude (prevents overflow in downstream calculations).
_MAX_AMOUNT = Decimal("99999999999999.9999")


@dataclass(frozen=True)
class Money:
    """Decimal-backed money value used by event budget concepts."""

    amount: Decimal

    def __init__(self, amount: MoneyInput):
        coerced = self._coerce_amount(amount)
        object.__setattr__(self, "amount", coerced)

    def __add__(self, other: MoneyInput) -> "Money":
        return Money(self.amount + self._coerce_amount(other))

    def __sub__(self, other: MoneyInput) -> "Money":
        return Money(self.amount - self._coerce_amount(other))

    def __lt__(self, other: MoneyInput) -> bool:
        return self.amount < self._coerce_amount(other)

    def __le__(self, other: MoneyInput) -> bool:
        return self.amount <= self._coerce_amount(other)

    def __gt__(self, other: MoneyInput) -> bool:
        return self.amount > self._coerce_amount(other)

    def __ge__(self, other: MoneyInput) -> bool:
        return self.amount >= self._coerce_amount(other)

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, (Money, Decimal, int, str)):
            return NotImplemented
        return self.amount == self._coerce_amount(other)

    @staticmethod
    def _coerce_amount(amount: MoneyInput) -> Decimal:
        if isinstance(amount, Money):
            return amount.amount
        if isinstance(amount, Decimal):
            raw = amount
        elif isinstance(amount, int):
            raw = Decimal(amount)
        elif isinstance(amount, str):
            try:
                raw = Decimal(amount)
            except InvalidOperation:
                raise TypeError(f"Money amount '{amount}' is not a valid decimal value")
        else:
            raise TypeError("Money amount must be Money, Decimal, int, or str")

        # Reject negative zero (Decimal("-0") == Decimal("0") but sign differs).
        if raw.is_zero():
            raw = Decimal("0")

        # Enforce precision limit.
        if raw.as_tuple().exponent < -MAX_DECIMAL_PLACES:
            raise ValueError(
                f"Money amount has too many decimal places "
                f"(max {MAX_DECIMAL_PLACES}): {amount}"
            )

        # Enforce magnitude limit.
        if raw < 0:
            if -raw > _MAX_AMOUNT:
                raise ValueError(
                    f"Money amount magnitude exceeds maximum: {amount}"
                )
        elif raw > _MAX_AMOUNT:
            raise ValueError(f"Money amount exceeds maximum: {amount}")

        return raw

    @classmethod
    def zero(cls) -> "Money":
        """Return a canonical zero Money value."""
        return cls(Decimal("0"))
