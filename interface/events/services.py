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
from infrastructure.events.repos.guests.guest_repository import GuestEntryRepository
from infrastructure.events.repos.invitation.invitation_repository import (
    InvitationRepository,
)
from infrastructure.events.repos.timeline.timeline_repository import (
    TimelineBlockRepository,
)
from infrastructure.events.repos.workspace.stage_repository import StageRepository


def _get_event_repo():
    return EventRepository()


def _get_collaborator_repo():
    return CollaboratorRepository()


def _get_collaborator_invitation_repo():
    return CollaboratorInvitationRepository()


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


def get_event_query_handlers():
    return EventQueryHandlers(
        event_repo=_get_event_repo(),
        collaborator_repo=_get_collaborator_repo(),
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


def get_invitation_command_handlers():
    return InvitationCommandHandlers(
        invitation_repo=InvitationRepository(),
        event_repo=_get_event_repo(),
        guest_repo=GuestEntryRepository(),
        event_dispatcher=EventDispatcher(),
    )


def get_invitation_query_handlers():
    return InvitationQueryHandlers(
        invitation_repo=InvitationRepository(),
        event_repo=_get_event_repo(),
        collaborator_repo=_get_collaborator_repo(),
        guest_repo=GuestEntryRepository(),
    )


def get_collaboration_command_handlers():
    return CollaborationCommandHandlers(
        collaborator_repo=_get_collaborator_repo(),
        invitation_repo=_get_collaborator_invitation_repo(),
        event_repo=_get_event_repo(),
        event_dispatcher=EventDispatcher(),
    )


def get_collaboration_query_handlers():
    return CollaborationQueryHandlers(
        collaborator_repo=_get_collaborator_repo(),
        invitation_repo=_get_collaborator_invitation_repo(),
    )


def get_timeline_query_handlers():
    return TimelineQueryHandlers(
        timeline_repo=TimelineBlockRepository(),
        event_repo=_get_event_repo(),
        collaborator_repo=_get_collaborator_repo(),
    )


def get_stage_repo():
    return StageRepository()


def get_unit_of_work():
    return EventUnitOfWorkImpl()


# ── Backward-compatible facades ──────────────────────────────────


class _EventCommandFacade:
    def __init__(self):
        self._event = get_event_command_handlers()
        self._checklist = get_checklist_command_handlers()
        self._budget = get_budget_command_handlers()
        self._guest = get_guest_command_handlers()
        self._timeline = get_timeline_command_handlers()

    def create_event(self, cmd):
        return self._event.create_event(cmd)

    def update_event(self, cmd):
        return self._event.update_event(cmd)

    def transition_status(self, cmd):
        return self._event.transition_status(cmd)

    def delete_event(self, cmd):
        return self._event.delete_event(cmd)

    # ── Explicit lifecycle methods ──────────────────────────────

    def complete_event(self, cmd):
        return self._event.complete_event(cmd)

    def cancel_event(self, cmd):
        return self._event.cancel_event(cmd)

    def archive_event(self, cmd):
        return self._event.archive_event(cmd)

    def restore_event(self, cmd):
        return self._event.restore_event(cmd)

    def clone_event(self, cmd):
        return self._event.clone_event(cmd)

    def create_checklist(self, cmd):
        return self._checklist.create_checklist(cmd)

    def complete_checklist(self, cmd):
        return self._checklist.complete_checklist(cmd)

    def update_checklist(self, cmd):
        return self._checklist.update_checklist(cmd)

    def add_checklist_item(self, cmd):
        return self._checklist.add_checklist_item(cmd)

    def update_checklist_item(self, cmd):
        return self._checklist.update_checklist_item(cmd)

    def add_budget_line(self, cmd):
        return self._budget.add_budget_line(cmd)

    def update_budget_line(self, cmd):
        return self._budget.update_budget_line(cmd)

    def add_guest(self, cmd):
        return self._guest.add_guest(cmd)

    def update_guest(self, cmd):
        return self._guest.update_guest(cmd)

    def delete_guest(self, cmd):
        return self._guest.delete_guest(cmd)

    def delete_checklist(self, cmd):
        return self._checklist.delete_checklist(cmd)

    def delete_checklist_item(self, cmd):
        return self._checklist.delete_checklist_item(cmd)

    def delete_budget_line(self, cmd):
        return self._budget.delete_budget_line(cmd)

    def add_timeline_block(self, cmd):
        return self._timeline.add_timeline_block(cmd)

    def update_timeline_block(self, cmd):
        return self._timeline.update_timeline_block(cmd)


class _EventQueryFacade:
    def __init__(self):
        self._event = get_event_query_handlers()
        self._checklist = get_checklist_query_handlers()
        self._budget = get_budget_query_handlers()
        self._guest = get_guest_query_handlers()
        self._timeline = get_timeline_query_handlers()

    def get_event(self, event_id, actor_id):
        return self._event.get_event(event_id, actor_id=actor_id)

    def list_my_events(self, actor_id):
        return self._event.list_my_events(actor_id=actor_id)

    def get_checklist(self, checklist_id, actor_id=None):
        return self._checklist.get_checklist(checklist_id, actor_id=actor_id)

    def list_checklists_by_event(self, event_id, actor_id=None):
        return self._checklist.list_checklists_by_event(event_id, actor_id=actor_id)

    def list_checklist_items(self, checklist_id, actor_id=None):
        return self._checklist.list_checklist_items(checklist_id, actor_id=actor_id)

    def list_budget_lines(self, event_id, actor_id=None):
        return self._budget.list_budget_lines(event_id, actor_id=actor_id)

    def list_guests(self, event_id, actor_id=None):
        return self._guest.list_guests(event_id, actor_id=actor_id)

    def list_timeline_blocks(self, event_id, actor_id=None):
        return self._timeline.list_timeline_blocks(event_id, actor_id=actor_id)

    def get_dashboard_summary(self, planner_id):
        event_qh = get_event_query_handlers()
        events = event_qh.list_my_events(actor_id=planner_id)
        checklist_item_repo = ChecklistItemRepository()
        total_estimated = 0.0
        total_actual = 0.0
        total_open = 0
        for ev in events:
            est, act = BudgetLineRepository().sum_costs_by_event(ev.id)
            total_estimated += est
            total_actual += act
            total_items, completed = checklist_item_repo.count_by_event(ev.id)
            total_open += total_items - completed
        budget_usage = (
            (total_actual / total_estimated * 100) if total_estimated > 0 else 0.0
        )
        from application.events.event.dtos import DashboardSummaryDTO

        sorted_events = sorted(events, key=lambda x: x.event_date)
        return DashboardSummaryDTO(
            active_events_count=len(events),
            open_tasks_count=total_open,
            budget_usage_percent=round(budget_usage, 1),
            vendors_linked_count=0,
            upcoming_events=sorted_events[:3],
            recent_tasks=[],
        )


def get_command_handlers():
    return _EventCommandFacade()


def get_query_handlers():
    return _EventQueryFacade()
