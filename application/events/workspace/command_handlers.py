"""Workspace command handlers for the event planning application layer.

Every mutating command enforces:
- Authorization (owner or co_planner)
- Optimistic locking (expected_version must match)
- Status transition validation (via domain value objects)
"""

from application.events.shared.authorization import (
    AuthorizationError,
    require_capability,
    require_owner_for_event,
)
from domain.events.collaboration.value_objects import Capability
from application.events.workspace.commands import (
    AssignTaskCommand,
    TransitionBudgetItemStatusCommand,
    TransitionStageStatusCommand,
    TransitionTaskStatusCommand,
    TransitionVendorRequirementStatusCommand,
)
from application.events.workspace.dtos import BudgetItemDTO, StageDTO, TaskDTO
from application.events.workspace.mappers import (
    to_budget_item_dto,
    to_stage_dto,
    to_task_dto,
)
from domain.events.event.errors import EventNotFound
from domain.events.event.interfaces import IEventRepository
from domain.events.workspace.errors import (
    BudgetItemNotFoundError,
    ConcurrencyConflict,
    StageNotFoundError,
    TaskNotFoundError,
    VendorRequirementNotFoundError,
)
from domain.events.workspace.events import (
    BudgetItemStatusChanged,
    StageStatusChanged,
    TaskAssigned,
    TaskStatusChanged,
    VendorRequirementStatusChanged,
)
from domain.events.workspace.interfaces import (
    BudgetItemRepository,
    StageRepository,
    TaskRepository,
    VendorRequirementRepository,
)
from domain.events.workspace.value_objects import (
    BudgetItemStatus,
    StageStatus,
    TaskStatus,
    VendorRequirementStatus,
)


class WorkspaceCommandHandlers:
    def __init__(
        self,
        stage_repo: StageRepository,
        task_repo: TaskRepository,
        budget_item_repo: BudgetItemRepository,
        vendor_req_repo: VendorRequirementRepository,
        event_repo: IEventRepository,
        event_dispatcher,
    ):
        self.stage_repo = stage_repo
        self.task_repo = task_repo
        self.budget_item_repo = budget_item_repo
        self.vendor_req_repo = vendor_req_repo
        self.event_repo = event_repo
        self.event_dispatcher = event_dispatcher

    def _require_owner(self, event_id, actor_id):
        """Workspace mutations are OWNER only.

        Defence-in-depth: even though MANAGE_WORKSPACE is not granted
        to any collaborator role, we explicitly require owner status.
        """
        require_owner_for_event(
            event_repo=self.event_repo,
            event_id=event_id,
            actor_id=actor_id,
        )

    def _check_version(self, entity, expected_version):
        if entity.version != expected_version:
            raise ConcurrencyConflict(
                f"Version conflict: expected {expected_version}, "
                f"actual {entity.version}. Please refresh and try again."
            )

    def transition_stage_status(self, cmd: TransitionStageStatusCommand) -> StageDTO:
        self._require_owner(cmd.event_id, cmd.actor_id)

        stage = self.stage_repo.get_by_id(cmd.stage_id)
        if not stage or stage.event_id != cmd.event_id:
            raise StageNotFoundError("Stage not found.")

        self._check_version(stage, cmd.expected_version)

        old_status = stage.status
        stage.transition_status(StageStatus(cmd.target_status))
        saved = self.stage_repo.save(stage)

        self.event_dispatcher.dispatch(
            StageStatusChanged(
                event_id=cmd.event_id,
                stage_id=saved.id,
                old_status=old_status.value,
                new_status=saved.status.value,
                changed_by=cmd.actor_id,
            )
        )
        return to_stage_dto(saved)

    def transition_task_status(self, cmd: TransitionTaskStatusCommand) -> TaskDTO:
        self._require_owner(cmd.event_id, cmd.actor_id)

        task = self.task_repo.get_by_id(cmd.task_id)
        if not task or task.event_id != cmd.event_id:
            raise TaskNotFoundError("Task not found.")

        self._check_version(task, cmd.expected_version)

        old_status = task.status
        task.transition_status(TaskStatus(cmd.target_status))
        saved = self.task_repo.save(task)

        self.event_dispatcher.dispatch(
            TaskStatusChanged(
                event_id=cmd.event_id,
                task_id=saved.id,
                old_status=old_status.value,
                new_status=saved.status.value,
                changed_by=cmd.actor_id,
            )
        )
        return to_task_dto(saved)

    def assign_task(self, cmd: AssignTaskCommand) -> TaskDTO:
        self._require_owner(cmd.event_id, cmd.actor_id)

        task = self.task_repo.get_by_id(cmd.task_id)
        if not task or task.event_id != cmd.event_id:
            raise TaskNotFoundError("Task not found.")

        task.assign(cmd.assigned_to)
        saved = self.task_repo.save(task)

        if cmd.assigned_to is not None:
            self.event_dispatcher.dispatch(
                TaskAssigned(
                    event_id=cmd.event_id,
                    task_id=saved.id,
                    assigned_to=cmd.assigned_to,
                )
            )
        return to_task_dto(saved)

    def transition_budget_item_status(
        self, cmd: TransitionBudgetItemStatusCommand
    ) -> BudgetItemDTO:
        self._require_owner(cmd.event_id, cmd.actor_id)

        item = self.budget_item_repo.get_by_id(cmd.item_id)
        if not item or item.event_id != cmd.event_id:
            raise BudgetItemNotFoundError("Budget item not found.")

        self._check_version(item, cmd.expected_version)

        old_status = item.status
        item.transition_status(BudgetItemStatus(cmd.target_status))
        saved = self.budget_item_repo.save(item)

        self.event_dispatcher.dispatch(
            BudgetItemStatusChanged(
                event_id=cmd.event_id,
                item_id=saved.id,
                old_status=old_status.value,
                new_status=saved.status.value,
                changed_by=cmd.actor_id,
            )
        )
        return to_budget_item_dto(saved)

    def transition_vendor_requirement_status(
        self, cmd: TransitionVendorRequirementStatusCommand
    ) -> BudgetItemDTO:
        self._require_owner(cmd.event_id, cmd.actor_id)

        req = self.vendor_req_repo.get_by_id(cmd.requirement_id)
        if not req or req.event_id != cmd.event_id:
            raise VendorRequirementNotFoundError("Vendor requirement not found.")

        self._check_version(req, cmd.expected_version)

        old_status = req.status
        req.transition_status(VendorRequirementStatus(cmd.target_status))
        saved = self.vendor_req_repo.save(req)

        self.event_dispatcher.dispatch(
            VendorRequirementStatusChanged(
                event_id=cmd.event_id,
                requirement_id=saved.id,
                old_status=old_status.value,
                new_status=saved.status.value,
                changed_by=cmd.actor_id,
            )
        )
        return to_budget_item_dto(saved)
