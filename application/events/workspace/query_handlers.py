"""Workspace query handlers for the event planning application layer."""

import uuid

from application.events.workspace.dtos import BudgetItemDTO, StageDTO, TaskDTO
from application.events.workspace.mappers import (
    to_budget_item_dto,
    to_stage_dto,
    to_task_dto,
)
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
    ):
        self.stage_repo = stage_repo
        self.task_repo = task_repo
        self.budget_item_repo = budget_item_repo

    def list_stages(self, event_id: uuid.UUID) -> list[StageDTO]:
        stages = self.stage_repo.list_by_event(event_id)
        return [to_stage_dto(s) for s in stages]

    def list_tasks_by_event(self, event_id: uuid.UUID) -> list[TaskDTO]:
        tasks = self.task_repo.list_by_event(event_id)
        return [to_task_dto(t) for t in tasks]

    def list_budget_items(self, event_id: uuid.UUID) -> list[BudgetItemDTO]:
        items = self.budget_item_repo.list_by_event(event_id)
        return [to_budget_item_dto(i) for i in items]
