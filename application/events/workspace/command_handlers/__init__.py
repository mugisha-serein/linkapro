"""Workspace command handlers — focused modules by responsibility.

Sub-modules:
    common               — shared authorization, version checking, entity building
    stage_handlers       — stage metadata updates and status transitions
    task_handlers        — task status transitions and assignment
    budget_handlers      — budget item status transitions
    vendor_requirement_handlers — vendor requirement status transitions
    generic_crud         — generic create/update/delete for workspace items

Backward compatibility:
    ``WorkspaceCommandHandlers`` is preserved as a facade class that
    delegates to the focused handler functions.  All existing callers
    continue to work unchanged.
"""

from .common import build_entity, check_version, repo_for_model, require_owner  # noqa: F401
from .stage_handlers import transition_stage_status, update_stage  # noqa: F401
from .task_handlers import assign_task, transition_task_status  # noqa: F401
from .budget_handlers import transition_budget_item_status  # noqa: F401
from .vendor_requirement_handlers import transition_vendor_requirement_status  # noqa: F401
from .generic_crud import create_workspace_item, delete_workspace_item, update_workspace_item  # noqa: F401

from application.events.workspace.dtos import BudgetItemDTO, StageDTO, TaskDTO, VendorRequirementDTO
from domain.events.event.interfaces import IEventRepository
from domain.events.workspace.interfaces import (
    BudgetItemRepository,
    DocumentRepository,
    QuestionAnswerRepository,
    StageRepository,
    TaskRepository,
    TimelineItemRepository,
    VendorRequirementRepository,
)


class WorkspaceCommandHandlers:
    """Facade that preserves backward compatibility.

    Every method delegates to the corresponding focused handler function.
    """

    def __init__(
        self,
        stage_repo: StageRepository,
        task_repo: TaskRepository,
        budget_item_repo: BudgetItemRepository,
        vendor_req_repo: VendorRequirementRepository,
        event_repo: IEventRepository,
        event_dispatcher,
        qa_repo: QuestionAnswerRepository | None = None,
        timeline_item_repo: TimelineItemRepository | None = None,
        document_repo: DocumentRepository | None = None,
    ):
        self.stage_repo = stage_repo
        self.task_repo = task_repo
        self.budget_item_repo = budget_item_repo
        self.vendor_req_repo = vendor_req_repo
        self.event_repo = event_repo
        self.event_dispatcher = event_dispatcher
        self.qa_repo = qa_repo
        self.timeline_item_repo = timeline_item_repo
        self.document_repo = document_repo

    def _require_owner(self, event_id, actor_id):
        require_owner(self.event_repo, event_id, actor_id)

    def _check_version(self, entity, expected_version):
        check_version(entity, expected_version)

    # ── Stage ──────────────────────────────────────────────────────

    def update_stage(self, cmd):
        return update_stage(self, cmd)

    def transition_stage_status(self, cmd):
        return transition_stage_status(self, cmd)

    # ── Task ───────────────────────────────────────────────────────

    def transition_task_status(self, cmd):
        return transition_task_status(self, cmd)

    def assign_task(self, cmd):
        return assign_task(self, cmd)

    # ── Budget ─────────────────────────────────────────────────────

    def transition_budget_item_status(self, cmd):
        return transition_budget_item_status(self, cmd)

    # ── Vendor Requirement ─────────────────────────────────────────

    def transition_vendor_requirement_status(self, cmd):
        return transition_vendor_requirement_status(self, cmd)

    # ── Generic CRUD ───────────────────────────────────────────────

    def create_workspace_item(self, cmd):
        return create_workspace_item(self, cmd)

    def update_workspace_item(self, cmd):
        return update_workspace_item(self, cmd)

    def delete_workspace_item(self, cmd):
        return delete_workspace_item(self, cmd)
