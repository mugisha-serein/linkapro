"""Timeline item repository — Django ORM implementation."""

import uuid

from django.core.exceptions import ObjectDoesNotExist

from domain.events.workspace.entity import EventTimelineItem
from domain.events.workspace.interfaces import (
    TimelineItemRepository as ITimelineItemRepository,
)
from domain.events.workspace.value_objects import TimelineItemStatus
from infrastructure.events.models import EventTimelineItem as DjangoTimelineItem


class TimelineItemRepository(ITimelineItemRepository):
    def get_by_id(self, item_id: uuid.UUID) -> EventTimelineItem | None:
        try:
            obj = DjangoTimelineItem.objects.get(id=item_id)
            return self._to_domain(obj)
        except ObjectDoesNotExist:
            return None

    def list_by_event(self, event_id: uuid.UUID) -> list[EventTimelineItem]:
        objs = DjangoTimelineItem.objects.filter(event_id=event_id).order_by(
            "scheduled_at", "order"
        )
        return [self._to_domain(obj) for obj in objs]

    def save(self, item: EventTimelineItem) -> EventTimelineItem:
        try:
            obj = DjangoTimelineItem.objects.get(id=item.id)
        except DjangoTimelineItem.DoesNotExist:
            obj = DjangoTimelineItem(id=item.id)

        obj.event_id = item.event_id
        obj.stage_id = item.stage_id
        obj.title = item.title
        obj.scheduled_at = item.scheduled_at
        obj.location = item.location
        obj.description = item.description
        obj.status = item.status.value
        obj.order = item.order
        obj.version = item.version
        obj.save()
        return self._to_domain(obj)

    def delete(self, item_id: uuid.UUID) -> None:
        DjangoTimelineItem.objects.filter(id=item_id).delete()

    def _to_domain(self, model: DjangoTimelineItem) -> EventTimelineItem:
        return EventTimelineItem(
            id=model.id,
            event_id=model.event_id,
            stage_id=model.stage_id,
            title=model.title,
            scheduled_at=model.scheduled_at,
            location=model.location,
            description=model.description,
            status=TimelineItemStatus(model.status),
            order=model.order,
            version=model.version,
            created_at=model.created_at,
            updated_at=model.updated_at,
        )
