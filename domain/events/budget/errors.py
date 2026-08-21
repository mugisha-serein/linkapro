class NegativeBudgetAmount(ValueError):
    """Raised when a budget amount is below zero."""


class BudgetLineNotFound(ValueError):
    """Raised when a budget line cannot be found."""


class BudgetAmountExceedsLimit(ValueError):
    """Raised when a budget line amount exceeds the allowed ceiling."""
