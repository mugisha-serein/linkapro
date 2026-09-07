"""Workspace query handlers — focused modules by responsibility.

Sub-modules:
    common          — shared OWNER-only authorization
    stage_queries   — stage listing
    task_queries    — task listing
    budget_queries  — budget item listing

Backward compatibility:
    ``WorkspaceQueryHandlers`` is preserved as a facade class that
    delegates to the focused query functions.  All existing callers
    continue to work unchanged.
"""

import uuid

from .common import require_owner_access  # noqa: F401
from .stage_queries import list_stages  # noqa: F401
from .task_queries import list_tasks_by_event  # noqa: F401
from .budget_queries import list_budget_items  # noqa: F401

from application.events.workspace.dtos import BudgetItemDTO, StageDTO, TaskDTO
from domain.events.event.interfaces import IEventRepository
from domain.events.workspace.interfaces import (
    BudgetItemRepository,
    StageRepository,
    TaskRepository,
)


class WorkspaceQueryHandlers:
    """Facade that preserves backward compatibility.

    Every method delegates to the corresponding focused query function.
    """

    def __init__(
        self,
        stage_repo: StageRepository,
        task_repo: TaskRepository,
        budget_item_repo: BudgetItemRepository,
        event_repo: IEventRepository | None = None,
    ):
        self.stage_repo = stage_repo
        self.task_repo = task_repo
        self.budget_item_repo = budget_item_repo
        self.event_repo = event_repo

    def list_stages(
        self, event_id: uuid.UUID, actor_id: uuid.UUID | None = None
    ) -> list[StageDTO]:
        return list_stages(
            self.stage_repo, event_id, actor_id, self.event_repo
        )

    def list_tasks_by_event(
        self, event_id: uuid.UUID, actor_id: uuid.UUID | None = None
    ) -> list[TaskDTO]:
        return list_tasks_by_event(
            self.task_repo, event_id, actor_id, self.event_repo
        )

    def list_budget_items(
        self, event_id: uuid.UUID, actor_id: uuid.UUID | None = None
    ) -> list[BudgetItemDTO]:
        return list_budget_items(
            self.budget_item_repo, event_id, actor_id, self.event_repo
        )

    def _require_owner_access(self, event_id: uuid.UUID, actor_id: uuid.UUID) -> None:
        """Workspace is OWNER-ONLY.

        Co-planners and vendors are explicitly denied workspace access.
        Uses the centralized Application authorization mechanism.
        """
        require_owner_access(self.event_repo, event_id, actor_id)
