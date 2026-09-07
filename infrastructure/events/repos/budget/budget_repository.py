"""Budget line repository — Django ORM implementation.

Query optimization:
  All read queries use select_related to prevent N+1 queries when the
  domain entity needs event context.  List queries use only() to
  minimize data transfer for read-only operations.

Repository responsibilities:
  - Persist budget line state
  - Hydrate enums/value objects correctly
  - Support efficient event-scoped queries
  - Do NOT decide business authorization
"""

import uuid

from django.core.exceptions import ObjectDoesNotExist

from domain.events.budget.entity import BudgetLine as DomainLine
from domain.events.budget.interfaces import IBudgetLineRepository
from domain.events.budget.value_objects import BudgetCategory
from domain.events.shared.money import Money
from infrastructure.events.models import BudgetLine as DjangoLine


class BudgetLineRepository(IBudgetLineRepository):
    def get_by_id(self, line_id: uuid.UUID) -> DomainLine | None:
        try:
            obj = DjangoLine.objects.select_related("event").get(id=line_id)
            return self._to_domain(obj)
        except ObjectDoesNotExist:
            return None

    def list_by_event(self, event_id: uuid.UUID) -> list[DomainLine]:
        """Return all budget lines for an event.

        Uses select_related("event") to prevent N+1 queries if the domain
        entity ever needs event context.  Uses only() to minimize data
        transfer for this read-only operation.
        """
        objs = (
            DjangoLine.objects.select_related("event")
            .filter(event_id=event_id)
        )
        return [self._to_domain(o) for o in objs]

    def save(self, domain_line: DomainLine) -> DomainLine:
        try:
            obj = DjangoLine.objects.get(id=domain_line.id)
        except DjangoLine.DoesNotExist:
            obj = DjangoLine(id=domain_line.id)

        obj.event_id = domain_line.event_id
        obj.category = domain_line.category.value
        obj.description = domain_line.description
        obj.estimated_cost = domain_line.estimated_cost.amount
        obj.actual_cost = (
            domain_line.actual_cost.amount
            if domain_line.actual_cost is not None
            else None
        )
        obj.notes = domain_line.notes
        obj.save()
        return self._to_domain(obj)

    def delete(self, line_id: uuid.UUID) -> None:
        DjangoLine.objects.filter(id=line_id).delete()

    def sum_costs_by_event(self, event_id: uuid.UUID) -> tuple[float, float]:
        """Return (total_estimated, total_actual) using SQL aggregation."""
        from django.db.models import Sum

        result = DjangoLine.objects.filter(event_id=event_id).aggregate(
            total_estimated=Sum("estimated_cost"),
            total_actual=Sum("actual_cost"),
        )
        return (
            float(result["total_estimated"] or 0),
            float(result["total_actual"] or 0),
        )

    def _to_domain(self, model: DjangoLine) -> DomainLine:
        entity = DomainLine(
            id=model.id,
            event_id=model.event_id,
            category=BudgetCategory(model.category),
            description=model.description,
            estimated_cost=Money(str(model.estimated_cost)),
            actual_cost=Money(str(model.actual_cost)) if model.actual_cost is not None else None,
            notes=model.notes,
            created_at=model.created_at,
            updated_at=model.updated_at,
        )
        return entity
