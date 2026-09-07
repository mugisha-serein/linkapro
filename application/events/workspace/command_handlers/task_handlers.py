"""Task command handlers.

Handles task status transitions and assignment.
"""

from application.events.workspace.commands import (
    AssignTaskCommand,
    TransitionTaskStatusCommand,
)
from application.events.workspace.dtos import TaskDTO
from application.events.workspace.mappers import to_task_dto
from domain.events.workspace.errors import TaskNotFoundError
from domain.events.workspace.events import TaskAssigned, TaskStatusChanged
from domain.events.workspace.value_objects import TaskStatus


def transition_task_status(handler, cmd: TransitionTaskStatusCommand) -> TaskDTO:
    """Transition task to a target status."""
    handler._require_owner(cmd.event_id, cmd.actor_id)

    task = handler.task_repo.get_by_id(cmd.task_id)
    if not task or task.event_id != cmd.event_id:
        raise TaskNotFoundError("Task not found.")

    handler._check_version(task, cmd.expected_version)

    old_status = task.status
    task.transition_status(TaskStatus(cmd.target_status))
    saved = handler.task_repo.save(task)

    handler.event_dispatcher.dispatch(
        TaskStatusChanged(
            event_id=cmd.event_id,
            task_id=saved.id,
            old_status=old_status.value,
            new_status=saved.status.value,
            changed_by=cmd.actor_id,
        )
    )
    return to_task_dto(saved)


def assign_task(handler, cmd: AssignTaskCommand) -> TaskDTO:
    """Assign or unassign a task."""
    handler._require_owner(cmd.event_id, cmd.actor_id)

    task = handler.task_repo.get_by_id(cmd.task_id)
    if not task or task.event_id != cmd.event_id:
        raise TaskNotFoundError("Task not found.")

    task.assign(cmd.assigned_to)
    saved = handler.task_repo.save(task)

    if cmd.assigned_to is not None:
        handler.event_dispatcher.dispatch(
            TaskAssigned(
                event_id=cmd.event_id,
                task_id=saved.id,
                assigned_to=cmd.assigned_to,
            )
        )
    return to_task_dto(saved)
