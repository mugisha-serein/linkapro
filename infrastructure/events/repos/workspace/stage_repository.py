"""Stage repository — Django ORM implementation."""

import uuid

from django.core.exceptions import ObjectDoesNotExist

from domain.events.workspace.entity import EventStage
from domain.events.workspace.interfaces import StageRepository as IStageRepository
from domain.events.workspace.value_objects import StageStatus
from infrastructure.events.models import EventStage as DjangoStage


class StageRepository(IStageRepository):
    def get_by_id(self, stage_id: uuid.UUID) -> EventStage | None:
        try:
            obj = DjangoStage.objects.get(id=stage_id)
            return self._to_domain(obj)
        except ObjectDoesNotExist:
            return None

    def list_by_event(self, event_id: uuid.UUID) -> list[EventStage]:
        objs = DjangoStage.objects.filter(event_id=event_id).order_by("order")
        return [self._to_domain(obj) for obj in objs]

    def save(self, stage: EventStage) -> EventStage:
        try:
            obj = DjangoStage.objects.get(id=stage.id)
        except DjangoStage.DoesNotExist:
            obj = DjangoStage(id=stage.id)

        obj.event_id = stage.event_id
        obj.name = stage.name
        obj.slug = stage.slug
        obj.description = stage.description
        obj.status = stage.status.value
        obj.order = stage.order
        obj.version = stage.version
        obj.save()
        return self._to_domain(obj)

    def delete(self, stage_id: uuid.UUID) -> None:
        DjangoStage.objects.filter(id=stage_id).delete()

    def _to_domain(self, model: DjangoStage) -> EventStage:
        return EventStage(
            id=model.id,
            event_id=model.event_id,
            name=model.name,
            slug=model.slug,
            description=model.description,
            status=StageStatus(model.status),
            order=model.order,
            version=model.version,
            created_at=model.created_at,
            updated_at=model.updated_at,
        )
