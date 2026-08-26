import uuid

from application.events.checklists.dtos import ChecklistDTO, ChecklistItemDTO
from application.events.checklists.mappers import (
    to_checklist_dto,
    to_checklist_item_dto,
)
from application.events.shared.authorization import (
    AuthorizationError,
)
from domain.events.checklists.interfaces import (
    IChecklistItemRepository,
    IChecklistRepository,
)
from domain.events.collaboration.interfaces import CollaboratorRepository
from domain.events.event.errors import EventNotFound
from domain.events.event.interfaces import IEventRepository


class ChecklistQueryHandlers:
    def __init__(
        self,
        checklist_repo: IChecklistRepository,
        checklist_item_repo: IChecklistItemRepository,
        event_repo: IEventRepository | None = None,
        collaborator_repo: CollaboratorRepository | None = None,
    ):
        self.checklist_repo = checklist_repo
        self.checklist_item_repo = checklist_item_repo
        self.event_repo = event_repo
        self.collaborator_repo = collaborator_repo

    def get_checklist(
        self,
        checklist_id: uuid.UUID,
        actor_id: uuid.UUID | None = None,
    ) -> ChecklistDTO | None:
        checklist = self.checklist_repo.get_by_id(checklist_id)
        if not checklist:
            return None
        if checklist.is_deleted:
            return None
        if actor_id is not None and self.event_repo is not None:
            self._require_read_access(checklist.event_id, actor_id)
        return to_checklist_dto(checklist)

    def list_checklists_by_event(
        self, event_id: uuid.UUID, actor_id: uuid.UUID | None = None
    ) -> list[ChecklistDTO]:
        if actor_id is not None and self.event_repo is not None:
            self._require_read_access(event_id, actor_id)
        checklists = self.checklist_repo.list_by_event(event_id)
        return [to_checklist_dto(c) for c in checklists]

    def list_checklist_items(
        self,
        checklist_id: uuid.UUID,
        actor_id: uuid.UUID | None = None,
    ) -> list[ChecklistItemDTO]:
        checklist = self.checklist_repo.get_by_id(checklist_id)
        if not checklist:
            return []
        if checklist.is_deleted:
            return []
        if actor_id is not None and self.event_repo is not None:
            self._require_read_access(checklist.event_id, actor_id)
        items = self.checklist_item_repo.list_by_checklist(checklist_id)
        return [to_checklist_item_dto(i) for i in items]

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
            "You do not have permission to view this event's checklists."
        )
