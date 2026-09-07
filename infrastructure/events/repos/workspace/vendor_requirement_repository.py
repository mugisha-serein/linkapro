"""Vendor requirement repository — Django ORM implementation."""

import uuid

from django.core.exceptions import ObjectDoesNotExist

from domain.events.shared.money import Money
from domain.events.workspace.entity import EventVendorRequirement
from domain.events.workspace.interfaces import (
    VendorRequirementRepository as IVendorRequirementRepository,
)
from domain.events.workspace.value_objects import VendorRequirementStatus
from infrastructure.events.models import EventVendorRequirement as DjangoVendorReq


class VendorRequirementRepository(IVendorRequirementRepository):
    def get_by_id(self, requirement_id: uuid.UUID) -> EventVendorRequirement | None:
        try:
            obj = DjangoVendorReq.objects.get(id=requirement_id)
            return self._to_domain(obj)
        except ObjectDoesNotExist:
            return None

    def list_by_stage(self, stage_id: uuid.UUID) -> list[EventVendorRequirement]:
        objs = DjangoVendorReq.objects.filter(stage_id=stage_id).order_by("order")
        return [self._to_domain(obj) for obj in objs]

    def list_by_event(self, event_id: uuid.UUID) -> list[EventVendorRequirement]:
        objs = DjangoVendorReq.objects.filter(event_id=event_id).order_by(
            "stage__order", "order"
        )
        return [self._to_domain(obj) for obj in objs]

    def save(self, requirement: EventVendorRequirement) -> EventVendorRequirement:
        try:
            obj = DjangoVendorReq.objects.get(id=requirement.id)
        except DjangoVendorReq.DoesNotExist:
            obj = DjangoVendorReq(id=requirement.id)

        obj.event_id = requirement.event_id
        obj.stage_id = requirement.stage_id
        obj.category = requirement.category
        obj.title = requirement.title
        obj.description = requirement.description
        obj.minimum_budget = (
            requirement.minimum_budget.amount if requirement.minimum_budget else None
        )
        obj.maximum_budget = (
            requirement.maximum_budget.amount if requirement.maximum_budget else None
        )
        obj.status = requirement.status.value
        obj.notes = requirement.notes
        obj.order = requirement.order
        obj.version = requirement.version
        obj.save()
        return self._to_domain(obj)

    def delete(self, requirement_id: uuid.UUID) -> None:
        DjangoVendorReq.objects.filter(id=requirement_id).delete()

    def _to_domain(self, model: DjangoVendorReq) -> EventVendorRequirement:
        return EventVendorRequirement(
            id=model.id,
            event_id=model.event_id,
            stage_id=model.stage_id,
            category=model.category,
            title=model.title,
            description=model.description,
            minimum_budget=Money(str(model.minimum_budget))
            if model.minimum_budget
            else None,
            maximum_budget=Money(str(model.maximum_budget))
            if model.maximum_budget
            else None,
            status=VendorRequirementStatus(model.status),
            notes=model.notes,
            order=model.order,
            version=model.version,
            created_at=model.created_at,
            updated_at=model.updated_at,
        )
