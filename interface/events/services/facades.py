"""Backward-compatible facade classes for the Event context.

These are THIN delegation layers.  They contain zero business logic,
zero authorization policy, and zero ORM access.

All actual use-case logic lives in the Application layer.
"""

from interface.events.services.factories import (
    get_budget_query_handlers,
    get_checklist_query_handlers,
    get_event_command_handlers,
    get_event_query_handlers,
    get_guest_query_handlers,
    get_timeline_query_handlers,
    get_vendor_assignment_command_handlers,
    get_vendor_assignment_query_handlers,
    get_budget_command_handlers,
    get_checklist_command_handlers,
    get_guest_command_handlers,
    get_timeline_command_handlers,
    _get_event_repo,
    _get_vendor_assignment_repo,
)


class _EventCommandFacade:
    """Thin command facade — delegates every call to the Application handler."""

    def __init__(self):
        self._event = get_event_command_handlers()
        self._checklist = get_checklist_command_handlers()
        self._budget = get_budget_command_handlers()
        self._guest = get_guest_command_handlers()
        self._timeline = get_timeline_command_handlers()

    # ── Event commands ─────────────────────────────────────────

    def create_event(self, cmd):
        return self._event.create_event(cmd)

    def update_event(self, cmd):
        return self._event.update_event(cmd)

    def transition_status(self, cmd):
        return self._event.transition_status(cmd)

    def delete_event(self, cmd):
        return self._event.delete_event(cmd)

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

    # ── Checklist commands ─────────────────────────────────────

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

    def delete_checklist(self, cmd):
        return self._checklist.delete_checklist(cmd)

    def delete_checklist_item(self, cmd):
        return self._checklist.delete_checklist_item(cmd)

    # ── Budget commands ────────────────────────────────────────

    def add_budget_line(self, cmd):
        return self._budget.add_budget_line(cmd)

    def update_budget_line(self, cmd):
        return self._budget.update_budget_line(cmd)

    def delete_budget_line(self, cmd):
        return self._budget.delete_budget_line(cmd)

    # ── Guest commands ─────────────────────────────────────────

    def add_guest(self, cmd):
        return self._guest.add_guest(cmd)

    def update_guest(self, cmd):
        return self._guest.update_guest(cmd)

    def delete_guest(self, cmd):
        return self._guest.delete_guest(cmd)

    # ── Timeline commands ──────────────────────────────────────

    def add_timeline_block(self, cmd):
        return self._timeline.add_timeline_block(cmd)

    def update_timeline_block(self, cmd):
        return self._timeline.update_timeline_block(cmd)

    # ── Vendor assignment commands ─────────────────────────────

    def assign_vendor(self, cmd):
        return get_vendor_assignment_command_handlers().assign_vendor(cmd)

    def update_vendor_assignment(self, cmd):
        return get_vendor_assignment_command_handlers().update_assignment(cmd)

    def remove_vendor_assignment(self, cmd):
        return get_vendor_assignment_command_handlers().remove_assignment(cmd)


class _EventQueryFacade:
    """Thin query facade — delegates every call to the Application handler."""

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

    # ── Vendor assignment queries ──────────────────────────────

    def list_vendor_assignments(self, event_id, actor_id):
        from application.events.event.vendor_assignment_commands import (
            ListVendorAssignmentsQuery,
        )
        cmd = ListVendorAssignmentsQuery(event_id=event_id, actor_id=actor_id)
        return get_vendor_assignment_query_handlers().list_assignments(cmd)

    def count_linked_vendors(self, planner_id):
        from application.events.event.vendor_assignment_commands import (
            CountVendorsLinkedQuery,
        )
        cmd = CountVendorsLinkedQuery(planner_id=planner_id)
        return get_vendor_assignment_query_handlers().count_linked_vendors(cmd)

    # ── Dashboard — thin delegation only ───────────────────────

    def get_dashboard_summary(self, planner_id):
        from application.events.event.dashboard import DashboardQueryHandler
        from infrastructure.events.repos.budget.budget_repository import BudgetLineRepository
        from infrastructure.events.repos.checklists.checklist_item_repository import (
            ChecklistItemRepository,
        )

        handler = DashboardQueryHandler(
            event_repo=_get_event_repo(),
            budget_repo=BudgetLineRepository(),
            checklist_item_repo=ChecklistItemRepository(),
            vendor_assignment_repo=_get_vendor_assignment_repo(),
        )
        return handler.get_dashboard_summary(planner_id)
