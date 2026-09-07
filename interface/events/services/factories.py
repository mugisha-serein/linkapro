"""Event context composition root — dependency construction factories.

Every function here answers: "How do I construct this dependency?"
No business logic belongs here.
"""

from application.events.budget.command_handlers import BudgetCommandHandlers
from application.events.budget.query_handlers import BudgetQueryHandlers
from application.events.checklists.command_handlers import ChecklistCommandHandlers
from application.events.checklists.query_handlers import ChecklistQueryHandlers
from application.events.collaboration.command_handlers import CollaborationCommandHandlers
from application.events.collaboration.query_handlers import CollaborationQueryHandlers
from application.events.event.command_handlers import EventCommandHandlers
from application.events.event.query_handlers import EventQueryHandlers
from application.events.guests.command_handlers import GuestCommandHandlers
from application.events.guests.query_handlers import GuestQueryHandlers
from application.events.invitation.command_handlers import InvitationCommandHandlers
from application.events.invitation.query_handlers import InvitationQueryHandlers
from application.events.shared.transaction import EventUnitOfWorkImpl
from application.events.timeline.command_handlers import TimelineCommandHandlers
from application.events.timeline.query_handlers import TimelineQueryHandlers
from infrastructure.events.dispatcher import EventDispatcher
from infrastructure.events.repos.budget.budget_repository import BudgetLineRepository
from infrastructure.events.repos.checklists.checklist_item_repository import (
    ChecklistItemRepository,
)
from infrastructure.events.repos.checklists.checklist_repository import (
    ChecklistRepository,
)
from infrastructure.events.repos.collaboration.collaborator_invitation_repository import (
    CollaboratorInvitationRepository,
)
from infrastructure.events.repos.collaboration.collaborator_repository import (
    CollaboratorRepository,
)
from infrastructure.events.repos.event.event_repository import EventRepository
from infrastructure.events.repos.event.vendor_assignment_repository import (
    VendorAssignmentRepository,
)
from infrastructure.events.repos.guests.guest_repository import GuestEntryRepository
from infrastructure.events.repos.invitation.invitation_repository import (
    InvitationRepository,
)
from infrastructure.events.repos.timeline.timeline_repository import (
    TimelineBlockRepository,
)
from infrastructure.events.repos.workspace.stage_repository import StageRepository


# ── Repository factories ─────────────────────────────────────────


def _get_event_repo():
    return EventRepository()


def _get_collaborator_repo():
    return CollaboratorRepository()


def _get_collaborator_invitation_repo():
    return CollaboratorInvitationRepository()


def _get_vendor_assignment_repo():
    return VendorAssignmentRepository()


def get_stage_repo():
    return StageRepository()


def _get_task_repo():
    from infrastructure.events.repos.workspace.task_repository import TaskRepository
    return TaskRepository()


def _get_budget_item_repo():
    from infrastructure.events.repos.workspace.budget_item_repository import (
        BudgetItemRepository,
    )
    return BudgetItemRepository()


def _get_vendor_req_repo():
    from infrastructure.events.repos.workspace.vendor_requirement_repository import (
        VendorRequirementRepository,
    )
    return VendorRequirementRepository()


# ── Command handler factories ────────────────────────────────────


def get_event_command_handlers():
    return EventCommandHandlers(
        event_repo=_get_event_repo(),
        event_dispatcher=EventDispatcher(),
        collaborator_repo=_get_collaborator_repo(),
    )


def get_checklist_command_handlers():
    return ChecklistCommandHandlers(
        checklist_repo=ChecklistRepository(),
        checklist_item_repo=ChecklistItemRepository(),
        event_dispatcher=EventDispatcher(),
        event_repo=_get_event_repo(),
        collaborator_repo=_get_collaborator_repo(),
    )


def get_budget_command_handlers():
    return BudgetCommandHandlers(
        budget_repo=BudgetLineRepository(),
        event_dispatcher=EventDispatcher(),
        event_repo=_get_event_repo(),
        collaborator_repo=_get_collaborator_repo(),
    )


def get_guest_command_handlers():
    return GuestCommandHandlers(
        guest_repo=GuestEntryRepository(),
        event_dispatcher=EventDispatcher(),
        event_repo=_get_event_repo(),
        collaborator_repo=_get_collaborator_repo(),
    )


def get_timeline_command_handlers():
    return TimelineCommandHandlers(
        timeline_repo=TimelineBlockRepository(),
        event_dispatcher=EventDispatcher(),
        event_repo=_get_event_repo(),
        collaborator_repo=_get_collaborator_repo(),
    )


def get_invitation_command_handlers():
    return InvitationCommandHandlers(
        invitation_repo=InvitationRepository(),
        event_repo=_get_event_repo(),
        guest_repo=GuestEntryRepository(),
        event_dispatcher=EventDispatcher(),
    )


def get_collaboration_command_handlers():
    return CollaborationCommandHandlers(
        collaborator_repo=_get_collaborator_repo(),
        invitation_repo=_get_collaborator_invitation_repo(),
        event_repo=_get_event_repo(),
        event_dispatcher=EventDispatcher(),
    )


def get_vendor_assignment_command_handlers():
    from application.events.event.vendor_assignment_handlers import (
        VendorAssignmentCommandHandlers,
    )
    return VendorAssignmentCommandHandlers(
        vendor_assignment_repo=_get_vendor_assignment_repo(),
        event_repo=_get_event_repo(),
        collaborator_repo=_get_collaborator_repo(),
    )


def _get_qa_repo():
    from infrastructure.events.repos.workspace.question_answer_repository import (
        QuestionAnswerRepository,
    )
    return QuestionAnswerRepository()


def _get_timeline_item_repo():
    from infrastructure.events.repos.workspace.timeline_item_repository import (
        TimelineItemRepository,
    )
    return TimelineItemRepository()


def _get_document_repo():
    from infrastructure.events.repos.workspace.document_repository import (
        DocumentRepository,
    )
    return DocumentRepository()


def get_workspace_command_handlers():
    from application.events.workspace.command_handlers import (
        WorkspaceCommandHandlers,
    )
    return WorkspaceCommandHandlers(
        stage_repo=StageRepository(),
        task_repo=_get_task_repo(),
        budget_item_repo=_get_budget_item_repo(),
        vendor_req_repo=_get_vendor_req_repo(),
        event_repo=_get_event_repo(),
        event_dispatcher=EventDispatcher(),
        qa_repo=_get_qa_repo(),
        timeline_item_repo=_get_timeline_item_repo(),
        document_repo=_get_document_repo(),
    )


# ── Query handler factories ──────────────────────────────────────


def get_event_query_handlers():
    return EventQueryHandlers(
        event_repo=_get_event_repo(),
        collaborator_repo=_get_collaborator_repo(),
        vendor_assignment_repo=_get_vendor_assignment_repo(),
    )


def get_checklist_query_handlers():
    return ChecklistQueryHandlers(
        checklist_repo=ChecklistRepository(),
        checklist_item_repo=ChecklistItemRepository(),
        event_repo=_get_event_repo(),
        collaborator_repo=_get_collaborator_repo(),
    )


def get_budget_query_handlers():
    return BudgetQueryHandlers(
        budget_repo=BudgetLineRepository(),
        event_repo=_get_event_repo(),
        collaborator_repo=_get_collaborator_repo(),
    )


def get_guest_query_handlers():
    return GuestQueryHandlers(
        guest_repo=GuestEntryRepository(),
        event_repo=_get_event_repo(),
        collaborator_repo=_get_collaborator_repo(),
    )


def get_invitation_query_handlers():
    return InvitationQueryHandlers(
        invitation_repo=InvitationRepository(),
        event_repo=_get_event_repo(),
        collaborator_repo=_get_collaborator_repo(),
        guest_repo=GuestEntryRepository(),
    )


def _get_vendor_event_reader():
    """Return the infrastructure vendor event read adapter (implements the port)."""
    from infrastructure.events.vendor_read_adapters import (
        DjangoVendorEventReadAdapter,
    )
    return DjangoVendorEventReadAdapter()


def _get_vendor_timeline_reader():
    """Return the infrastructure vendor timeline read adapter (implements the port)."""
    from infrastructure.events.vendor_read_adapters import (
        DjangoVendorTimelineReadAdapter,
    )
    return DjangoVendorTimelineReadAdapter()


def get_collaboration_query_handlers():
    return CollaborationQueryHandlers(
        collaborator_repo=_get_collaborator_repo(),
        invitation_repo=_get_collaborator_invitation_repo(),
        vendor_event_reader=_get_vendor_event_reader(),
        vendor_timeline_reader=_get_vendor_timeline_reader(),
    )


def get_timeline_query_handlers():
    return TimelineQueryHandlers(
        timeline_repo=TimelineBlockRepository(),
        event_repo=_get_event_repo(),
        collaborator_repo=_get_collaborator_repo(),
    )


def get_vendor_assignment_query_handlers():
    from application.events.event.vendor_assignment_handlers import (
        VendorAssignmentQueryHandlers,
    )
    return VendorAssignmentQueryHandlers(
        vendor_assignment_repo=_get_vendor_assignment_repo(),
        event_repo=_get_event_repo(),
        collaborator_repo=_get_collaborator_repo(),
    )


# ── Adapter / infrastructure factories ───────────────────────────


def _get_workspace_generator():
    """Return the infrastructure workspace generator (implements the port)."""
    from infrastructure.events.workspace_generator import DjangoWorkspaceGenerator
    return DjangoWorkspaceGenerator()# ── Workspace read port factories ─────────────────────────────

def _get_workspace_summary_reader():
    """Return the infrastructure workspace summary reader (implements the port)."""
    from infrastructure.events.workspace_summary_reader import (
        DjangoWorkspaceSummaryReader,
    )
    return DjangoWorkspaceSummaryReader()


def _get_activity_reader():
    """Return the infrastructure activity reader (implements the port)."""
    from infrastructure.events.activity_reader import DjangoActivityReader
    return DjangoActivityReader()


def _get_vendor_recommendation_reader():
    """Return the vendor recommendation reader (implements the Application port).

    Lives in Interface because vendor models are in interface.vendors.models.
    """
    from interface.events.vendor_recommendation_reader import (
        InterfaceVendorRecommendationReader,
    )
    return InterfaceVendorRecommendationReader()


# ── Unit of Work factory ─────────────────────────────────────────

def get_unit_of_work():
    return EventUnitOfWorkImpl()# ── Workspace use-case handler factories ────────────────


def get_generate_workspace_handler():
    """Return the Application handler for workspace generation."""
    from application.events.workspace.workspace_use_cases import (
        GenerateWorkspaceHandler,
    )
    return GenerateWorkspaceHandler(
        workspace_port=_get_workspace_generator(),
        event_repo=_get_event_repo(),
    )


def get_check_workspace_upgrade_handler():
    """Return the Application handler for workspace upgrade checks."""
    from application.events.workspace.workspace_use_cases import (
        CheckWorkspaceUpgradeHandler,
    )
    return CheckWorkspaceUpgradeHandler(
        workspace_port=_get_workspace_generator(),
        event_repo=_get_event_repo(),
    )


def get_migrate_workspace_handler():
    """Return the Application handler for workspace migration."""
    from application.events.workspace.workspace_use_cases import (
        MigrateWorkspaceHandler,
    )
    return MigrateWorkspaceHandler(
        workspace_port=_get_workspace_generator(),
        event_repo=_get_event_repo(),
    )


# ── Clone handler factory ────────────────────────────────


def get_clone_event_handler():
    from application.events.event.clone_handlers import CloneEventHandler
    from infrastructure.events.activity_logger import DjangoActivityLogger

    return CloneEventHandler(
        event_repo=_get_event_repo(),
        checklist_repo=ChecklistRepository(),
        checklist_item_repo=ChecklistItemRepository(),
        budget_repo=BudgetLineRepository(),
        guest_repo=GuestEntryRepository(),
        timeline_repo=TimelineBlockRepository(),
        collaborator_repo=_get_collaborator_repo(),
        event_dispatcher=EventDispatcher(),
        workspace_generator=_get_workspace_generator(),
        activity_logger=DjangoActivityLogger(),
        unit_of_work=EventUnitOfWorkImpl,
    )
