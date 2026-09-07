"""Task repository — Django ORM implementation."""

import uuid

from django.core.exceptions import ObjectDoesNotExist

from domain.events.workspace.entity import EventTask
from domain.events.workspace.interfaces import TaskRepository as ITaskRepository
from domain.events.workspace.value_objects import TaskStatus
from infrastructure.events.models import EventTask as DjangoTask


class TaskRepository(ITaskRepository):
    def get_by_id(self, task_id: uuid.UUID) -> EventTask | None:
        try:
            obj = DjangoTask.objects.get(id=task_id)
            return self._to_domain(obj)
        except ObjectDoesNotExist:
            return None

    def list_by_stage(self, stage_id: uuid.UUID) -> list[EventTask]:
        objs = DjangoTask.objects.filter(stage_id=stage_id).order_by("order")
        return [self._to_domain(obj) for obj in objs]

    def list_by_event(self, event_id: uuid.UUID) -> list[EventTask]:
        objs = DjangoTask.objects.filter(event_id=event_id).order_by(
            "stage__order", "order"
        )
        return [self._to_domain(obj) for obj in objs]

    def save(self, task: EventTask) -> EventTask:
        try:
            obj = DjangoTask.objects.get(id=task.id)
        except DjangoTask.DoesNotExist:
            obj = DjangoTask(id=task.id)

        obj.event_id = task.event_id
        obj.stage_id = task.stage_id
        obj.title = task.title
        obj.description = task.description
        # Coerce status to string: accept both TaskStatus enum and plain string.
        status = task.status
        obj.status = status.value if hasattr(status, "value") else str(status)
        obj.due_date = task.due_date
        # assigned_to is a UUID or None — store as string or empty.
        obj.assigned_to = str(task.assigned_to) if task.assigned_to else ""
        obj.notes = task.notes
        obj.order = task.order
        obj.version = task.version
        obj.save()
        return self._to_domain(obj)

    def delete(self, task_id: uuid.UUID) -> None:
        DjangoTask.objects.filter(id=task_id).delete()

    def _to_domain(self, model: DjangoTask) -> EventTask:
        # Explicit UUID conversion — no empty string fallback.
        assigned_to = None
        if model.assigned_to:
            try:
                assigned_to = uuid.UUID(model.assigned_to)
            except (ValueError, AttributeError):
                assigned_to = None

        return EventTask(
            id=model.id,
            event_id=model.event_id,
            stage_id=model.stage_id,
            title=model.title,
            description=model.description,
            status=TaskStatus(model.status),
            due_date=model.due_date,
            assigned_to=assigned_to,
            notes=model.notes,
            order=model.order,
            version=model.version,
            created_at=model.created_at,
            updated_at=model.updated_at,
        )
