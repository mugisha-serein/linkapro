"""Stage command handlers.

Handles stage metadata updates and status transitions.
"""

from application.events.workspace.commands import (
    TransitionStageStatusCommand,
    UpdateStageCommand,
)
from application.events.workspace.dtos import StageDTO
from application.events.workspace.mappers import to_stage_dto
from domain.events.workspace.errors import StageNotFoundError
from domain.events.workspace.events import StageStatusChanged
from domain.events.workspace.value_objects import StageStatus


def update_stage(handler, cmd: UpdateStageCommand) -> StageDTO:
    """Update stage metadata and/or transition status.

    Handles name, description, order updates and optional status transition
    in a single Application-level operation.
    """
    handler._require_owner(cmd.event_id, cmd.actor_id)

    stage = handler.stage_repo.get_by_id(cmd.stage_id)
    if not stage or stage.event_id != cmd.event_id:
        raise StageNotFoundError("Stage not found.")

    if cmd.expected_version is not None:
        handler._check_version(stage, cmd.expected_version)

    data = cmd.data
    old_status = stage.status

    if "name" in data:
        stage.name = data["name"]
    if "description" in data:
        stage.description = data["description"]
    if "order" in data:
        stage.order = data["order"]
    if "status" in data:
        stage.transition_status(StageStatus(data["status"]))

    stage.version += 1
    saved = handler.stage_repo.save(stage)

    # Dispatch domain event only if status actually changed.
    if saved.status != old_status:
        handler.event_dispatcher.dispatch(
            StageStatusChanged(
                event_id=cmd.event_id,
                stage_id=saved.id,
                old_status=old_status.value,
                new_status=saved.status.value,
                changed_by=cmd.actor_id,
            )
        )

    return to_stage_dto(saved)


def transition_stage_status(handler, cmd: TransitionStageStatusCommand) -> StageDTO:
    """Transition stage to a target status."""
    handler._require_owner(cmd.event_id, cmd.actor_id)

    stage = handler.stage_repo.get_by_id(cmd.stage_id)
    if not stage or stage.event_id != cmd.event_id:
        raise StageNotFoundError("Stage not found.")

    handler._check_version(stage, cmd.expected_version)

    old_status = stage.status
    stage.transition_status(StageStatus(cmd.target_status))
    saved = handler.stage_repo.save(stage)

    handler.event_dispatcher.dispatch(
        StageStatusChanged(
            event_id=cmd.event_id,
            stage_id=saved.id,
            old_status=old_status.value,
            new_status=saved.status.value,
            changed_by=cmd.actor_id,
        )
    )
    return to_stage_dto(saved)
