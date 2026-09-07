"""Task query handlers.

List tasks for an event with OWNER-only authorization.
"""

import uuid

from application.events.workspace.dtos import TaskDTO
from application.events.workspace.mappers import to_task_dto
from domain.events.event.interfaces import IEventRepository
from domain.events.workspace.interfaces import TaskRepository


def list_tasks_by_event(
    task_repo: TaskRepository,
    event_id: uuid.UUID,
    actor_id: uuid.UUID | None = None,
    event_repo: IEventRepository | None = None,
) -> list[TaskDTO]:
    """List all tasks for an event.

    Parameters
    ----------
    task_repo : TaskRepository
        Repository for task data retrieval.
    event_id : uuid.UUID
        The event to list tasks for.
    actor_id : uuid.UUID | None
        If provided, authorization is enforced (OWNER-only).
    event_repo : IEventRepository | None
        Required for authorization when actor_id is provided.
    """
    if actor_id is not None and event_repo is not None:
        from .common import require_owner_access
        require_owner_access(event_repo, event_id, actor_id)

    tasks = task_repo.list_by_event(event_id)
    return [to_task_dto(t) for t in tasks]
