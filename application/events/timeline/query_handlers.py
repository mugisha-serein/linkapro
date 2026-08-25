import uuid

from application.events.shared.authorization import (
    AuthorizationError,
    require_owner_or_co_planner,
)
from application.events.timeline.dtos import TimelineBlockDTO
from application.events.timeline.mappers import to_timeline_dto
from domain.events.collaboration.interfaces import CollaboratorRepository
from domain.events.event.errors import EventNotFound
from domain.events.event.interfaces import IEventRepository
from domain.events.timeline.interfaces import ITimelineBlockRepository


class TimelineQueryHandlers:
    def __init__(
        self,
        timeline_repo: ITimelineBlockRepository,
        event_repo: IEventRepository | None = None,
        collaborator_repo: CollaboratorRepository | None = None,
    ):
        self.timeline_repo = timeline_repo
        self.event_repo = event_repo
        self.collaborator_repo = collaborator_repo

    def list_timeline_blocks(
        self, event_id: uuid.UUID, actor_id: uuid.UUID | None = None
    ) -> list[TimelineBlockDTO]:
        if actor_id is not None and self.event_repo is not None:
            self._require_read_access(event_id, actor_id)
        blocks = self.timeline_repo.list_by_event(event_id)
        return [to_timeline_dto(block) for block in blocks]

    def _require_read_access(self, event_id: uuid.UUID, actor_id: uuid.UUID) -> None:
        event = self.event_repo.get_by_id(event_id)
        if not event:
            raise EventNotFound("Event not found")
        if event.planner_id == actor_id:
            return
        if self.collaborator_repo is not None:
            collab = self.collaborator_repo.get_by_event_and_user(event_id, actor_id)
            if collab and collab.is_active:
                return
        raise AuthorizationError(
            "You do not have permission to view this event's timeline."
        )
