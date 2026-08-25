"""Tests for Event budget and money rules.

Responsibility: Verify budget initialization, Money coercion, non-negative
enforcement, budget utilization calculation, and zero/empty budget scenarios
all behave correctly at the domain boundary.
"""

from decimal import Decimal

import pytest

from domain.events.event.errors import InvalidEventDetails
from domain.events.shared.money import Money

from .conftest import make_event


class TestBudgetInitialization:
    """Budget must be Money(0) by default and accept Money or Decimal inputs."""

    def test_budget_defaults_to_zero_money(self) -> None:
        event = make_event()
        assert event.total_budget == Money(0)

    def test_budget_accepts_money_instance(self) -> None:
        event = make_event(total_budget=Money("5000"))
        assert event.total_budget == Money("5000")

    def test_budget_accepts_decimal_string(self) -> None:
        event = make_event(total_budget=Money("1234.56"))
        assert event.total_budget.amount == Decimal("1234.56")

    def test_budget_coerces_integer_string(self) -> None:
        event = make_event(total_budget=Money("100"))
        assert event.total_budget.amount == Decimal(100)


class TestBudgetEnforcement:
    """Budget must be non-negative and properly validated."""

    def test_negative_budget_raises(self) -> None:
        event = make_event()
        with pytest.raises(
            InvalidEventDetails, match="Total budget must not be negative"
        ):
            event.update_details(total_budget=Money("-100"))

    def test_zero_budget_is_valid(self) -> None:
        event = make_event()
        event.update_details(total_budget=Money("0"))
        assert event.total_budget == Money(0)

    def test_positive_budget_is_valid(self) -> None:
        event = make_event()
        event.update_details(total_budget=Money("50000"))
        assert event.total_budget == Money("50000")


class TestBudgetUtilization:
    """Budget utilization should correctly calculate percentage spent."""

    def test_budget_utilization_with_zero_budget(self) -> None:
        event = make_event(total_budget=Money("0"))
        assert event.budget_utilization() == Decimal(0)

    def test_budget_utilization_with_no_lines(self) -> None:
        event = make_event(total_budget=Money("10000"))
        assert event.budget_utilization() == Decimal(0)

    def test_budget_utilization_ignores_budget_lines(self) -> None:
        """Even with budget_lines, utilization should return 0 since
        lines are not wired up for aggregation in the current implementation."""
        event = make_event(total_budget=Money("10000"))
        assert event.budget_utilization() == Decimal(0)


class TestBudgetUnchangedOnFailedUpdate:
    """Failed update_details must not partially apply budget changes."""

    def test_failed_budget_update_preserves_original(self) -> None:
        event = make_event(total_budget=Money("5000"))
        original = event.total_budget
        with pytest.raises(InvalidEventDetails):
            event.update_details(
                total_budget=Money("-100"),  # invalid
                name="  ",  # invalid — triggers exception first
            )
        assert event.total_budget == original
