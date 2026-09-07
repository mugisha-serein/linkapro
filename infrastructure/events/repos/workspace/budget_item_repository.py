"""Budget item repository — Django ORM implementation."""

import uuid

from django.core.exceptions import ObjectDoesNotExist

from domain.events.shared.money import Money
from domain.events.workspace.entity import EventBudgetItem
from domain.events.workspace.interfaces import (
    BudgetItemRepository as IBudgetItemRepository,
)
from domain.events.workspace.value_objects import BudgetItemStatus
from infrastructure.events.models import EventBudgetItem as DjangoBudgetItem


class BudgetItemRepository(IBudgetItemRepository):
    def get_by_id(self, item_id: uuid.UUID) -> EventBudgetItem | None:
        try:
            obj = DjangoBudgetItem.objects.get(id=item_id)
            return self._to_domain(obj)
        except ObjectDoesNotExist:
            return None

    def list_by_stage(self, stage_id: uuid.UUID) -> list[EventBudgetItem]:
        objs = DjangoBudgetItem.objects.filter(stage_id=stage_id).order_by("order")
        return [self._to_domain(obj) for obj in objs]

    def list_by_event(self, event_id: uuid.UUID) -> list[EventBudgetItem]:
        objs = DjangoBudgetItem.objects.filter(event_id=event_id).order_by(
            "stage__order", "order"
        )
        return [self._to_domain(obj) for obj in objs]

    def save(self, item: EventBudgetItem) -> EventBudgetItem:
        try:
            obj = DjangoBudgetItem.objects.get(id=item.id)
        except DjangoBudgetItem.DoesNotExist:
            obj = DjangoBudgetItem(id=item.id)

        obj.event_id = item.event_id
        obj.stage_id = item.stage_id
        obj.category = item.category
        obj.item = item.item
        obj.estimated_cost = item.estimated_cost.amount
        obj.actual_cost = item.actual_cost.amount if item.actual_cost else None
        obj.status = item.status.value
        obj.notes = item.notes
        obj.order = item.order
        obj.version = item.version
        obj.save()
        return self._to_domain(obj)

    def delete(self, item_id: uuid.UUID) -> None:
        DjangoBudgetItem.objects.filter(id=item_id).delete()

    def _to_domain(self, model: DjangoBudgetItem) -> EventBudgetItem:
        return EventBudgetItem(
            id=model.id,
            event_id=model.event_id,
            stage_id=model.stage_id,
            category=model.category,
            item=model.item,
            estimated_cost=Money(str(model.estimated_cost)),
            actual_cost=Money(str(model.actual_cost)) if model.actual_cost else None,
            status=BudgetItemStatus(model.status),
            notes=model.notes,
            order=model.order,
            version=model.version,
            created_at=model.created_at,
            updated_at=model.updated_at,
        )
