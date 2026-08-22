"""Checklist repository — Django ORM implementation."""

import uuid

from django.core.exceptions import ObjectDoesNotExist

from domain.events.checklists.entity import Checklist as DomainChecklist
from domain.events.checklists.interfaces import IChecklistRepository
from domain.events.checklists.value_objects import (
    ChecklistCategory,
    ChecklistPriority,
)
from interface.events.models import Checklist as DjangoChecklist


class ChecklistRepository(IChecklistRepository):
    def get_by_id(self, checklist_id: uuid.UUID) -> DomainChecklist | None:
        try:
            obj = DjangoChecklist.objects.get(id=checklist_id)
            return self._to_domain(obj)
        except ObjectDoesNotExist:
            return None

    def list_by_event(self, event_id: uuid.UUID) -> list[DomainChecklist]:
        objs = DjangoChecklist.objects.filter(event_id=event_id)
        return [self._to_domain(o) for o in objs]

    def save(self, domain: DomainChecklist) -> DomainChecklist:
        try:
            obj = DjangoChecklist.objects.get(id=domain.id)
        except DjangoChecklist.DoesNotExist:
            obj = DjangoChecklist(id=domain.id)
        obj.event_id = domain.event_id
        obj.name = domain.name
        obj.due_date = domain.due_date
        obj.priority = domain.priority.value
        obj.assigned_to = domain.assigned_to
        obj.category = domain.category.value
        obj.save()
        return self._to_domain(obj)

    def delete(self, checklist_id: uuid.UUID) -> None:
        DjangoChecklist.objects.filter(id=checklist_id).delete()

    def _to_domain(self, model: DjangoChecklist) -> DomainChecklist:
        return DomainChecklist(
            id=model.id,
            event_id=model.event_id,
            name=model.name,
            due_date=model.due_date,
            priority=ChecklistPriority(model.priority),
            assigned_to=model.assigned_to,
            category=ChecklistCategory(model.category),
            created_at=model.created_at,
            updated_at=model.updated_at,
        )
