"""Stage query handlers.

List stages for an event with OWNER-only authorization.
"""

import uuid

from application.events.workspace.dtos import StageDTO
from application.events.workspace.mappers import to_stage_dto
from domain.events.event.interfaces import IEventRepository
from domain.events.workspace.interfaces import StageRepository


def list_stages(
    stage_repo: StageRepository,
    event_id: uuid.UUID,
    actor_id: uuid.UUID | None = None,
    event_repo: IEventRepository | None = None,
) -> list[StageDTO]:
    """List all stages for an event.

    Parameters
    ----------
    stage_repo : StageRepository
        Repository for stage data retrieval.
    event_id : uuid.UUID
        The event to list stages for.
    actor_id : uuid.UUID | None
        If provided, authorization is enforced (OWNER-only).
    event_repo : IEventRepository | None
        Required for authorization when actor_id is provided.
    """
    if actor_id is not None and event_repo is not None:
        from .common import require_owner_access
        require_owner_access(event_repo, event_id, actor_id)

    stages = stage_repo.list_by_event(event_id)
    return [to_stage_dto(s) for s in stages]
