"""Workspace query handlers for the event planning application layer."""

import uuid

from application.events.shared.authorization import (
    AuthorizationError,
    require_owner_or_co_planner,
)
from application.events.workspace.dtos import BudgetItemDTO, StageDTO, TaskDTO
from application.events.workspace.mappers import (
    to_budget_item_dto,
    to_stage_dto,
    to_task_dto,
)
from domain.events.collaboration.interfaces import CollaboratorRepository
from domain.events.event.errors import EventNotFound
from domain.events.event.interfaces import IEventRepository
from domain.events.workspace.interfaces import (
    BudgetItemRepository,
    StageRepository,
    TaskRepository,
)


class WorkspaceQueryHandlers:
    def __init__(
        self,
        stage_repo: StageRepository,
        task_repo: TaskRepository,
        budget_item_repo: BudgetItemRepository,
        event_repo: IEventRepository | None = None,
        collaborator_repo: CollaboratorRepository | None = None,
    ):
        self.stage_repo = stage_repo
        self.task_repo = task_repo
        self.budget_item_repo = budget_item_repo
        self.event_repo = event_repo
        self.collaborator_repo = collaborator_repo

    def list_stages(
        self, event_id: uuid.UUID, actor_id: uuid.UUID | None = None
    ) -> list[StageDTO]:
        if actor_id is not None and self.event_repo is not None:
            self._require_read_access(event_id, actor_id)
        stages = self.stage_repo.list_by_event(event_id)
        return [to_stage_dto(s) for s in stages]

    def list_tasks_by_event(
        self, event_id: uuid.UUID, actor_id: uuid.UUID | None = None
    ) -> list[TaskDTO]:
        if actor_id is not None and self.event_repo is not None:
            self._require_read_access(event_id, actor_id)
        tasks = self.task_repo.list_by_event(event_id)
        return [to_task_dto(t) for t in tasks]

    def list_budget_items(
        self, event_id: uuid.UUID, actor_id: uuid.UUID | None = None
    ) -> list[BudgetItemDTO]:
        if actor_id is not None and self.event_repo is not None:
            self._require_read_access(event_id, actor_id)
        items = self.budget_item_repo.list_by_event(event_id)
        return [to_budget_item_dto(i) for i in items]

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
            "You do not have permission to view this event's workspace."
        )
