from application.events.budget.dtos import BudgetLineDTO
from domain.events.budget.entity import BudgetLine


def to_budget_dto(b: BudgetLine, currency: str = "") -> BudgetLineDTO:
    return BudgetLineDTO(
        id=b.id,
        event_id=b.event_id,
        category=b.category.value,
        description=b.description,
        estimated_cost=str(b.estimated_cost.amount),
        actual_cost=str(b.actual_cost.amount) if b.actual_cost is not None else None,
        notes=b.notes,
        currency=currency,
    )
