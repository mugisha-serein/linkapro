"""Checklist item repository — Django ORM implementation.

Query optimization:
  All read queries use select_related to prevent N+1 queries when the
  domain entity needs checklist context.  List queries use only() to
  minimize data transfer for read-only operations.

Repository responsibilities:
  - Persist checklist item state
  - Hydrate enums/value objects correctly
  - Support efficient event-scoped queries
  - Do NOT decide business authorization
"""

import uuid

from django.core.exceptions import ObjectDoesNotExist

from domain.events.checklists.interfaces import IChecklistItemRepository
from domain.events.checklists.item import ChecklistItem as DomainItem
from domain.events.checklists.value_objects import ChecklistItemStatus
from infrastructure.events.models import ChecklistItem as DjangoItem


class ChecklistItemRepository(IChecklistItemRepository):
    def get_by_id(self, item_id: uuid.UUID) -> DomainItem | None:
        try:
            obj = DjangoItem.objects.select_related("checklist").get(id=item_id)
            return self._to_domain(obj)
        except ObjectDoesNotExist:
            return None

    def list_by_checklist(self, checklist_id: uuid.UUID) -> list[DomainItem]:
        """Return all items for a checklist, ordered by order.

        Uses select_related("checklist") to prevent N+1 queries if the
        domain entity ever needs checklist context.  Uses only() to
        minimize data transfer for this read-only operation.
        """
        objs = (
            DjangoItem.objects.select_related("checklist")
            .filter(checklist_id=checklist_id)
            .order_by("order")
        )
        return [self._to_domain(o) for o in objs]

    def save(self, domain_item: DomainItem) -> DomainItem:
        try:
            obj = DjangoItem.objects.get(id=domain_item.id)
        except DjangoItem.DoesNotExist:
            obj = DjangoItem(id=domain_item.id)

        obj.checklist_id = domain_item.checklist_id
        obj.description = domain_item.description
        obj.status = domain_item.status.value
        obj.due_date = domain_item.due_date
        obj.assigned_to = domain_item.assigned_to
        obj.order = domain_item.order
        obj.save()
        return self._to_domain(obj)

    def delete(self, item_id: uuid.UUID) -> None:
        DjangoItem.objects.filter(id=item_id).delete()

    def count_by_event(self, event_id: uuid.UUID) -> tuple[int, int]:
        """Return (total_items, completed_items) using SQL aggregation."""
        from django.db.models import Count, Q

        result = DjangoItem.objects.filter(checklist__event_id=event_id).aggregate(
            total=Count("id"),
            completed=Count("id", filter=Q(status="completed")),
        )
        return result["total"], result["completed"]

    def _to_domain(self, model: DjangoItem) -> DomainItem:
        return DomainItem(
            id=model.id,
            checklist_id=model.checklist_id,
            description=model.description,
            status=ChecklistItemStatus(model.status),
            due_date=model.due_date,
            assigned_to=model.assigned_to,
            order=model.order,
            created_at=model.created_at,
            updated_at=model.updated_at,
        )
