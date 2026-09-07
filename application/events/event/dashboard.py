"""Application-level dashboard query handler.

Owns the business aggregation logic for the event dashboard.
The composition root (services.py) delegates to this handler.

Read optimization note:
  The current implementation queries budget/task data per-event.
  A future increment should add batch read ports to eliminate N+1.
  This handler must NOT import Infrastructure or Interface.
"""

from application.events.event.dtos import DashboardSummaryDTO
from application.events.event.mappers import to_event_dto
from domain.events.budget.interfaces import IBudgetLineRepository
from domain.events.checklists.interfaces import IChecklistItemRepository
from domain.events.event.interfaces import IEventRepository
from domain.events.event.vendor_assignment_interfaces import (
    IVendorAssignmentRepository,
)


class DashboardQueryHandler:
    """Application query handler for the event dashboard summary.

    Enforces planner scope: only the authenticated actor's own events
    are aggregated.  No caller-supplied planner_id is trusted.
    """

    def __init__(
        self,
        event_repo: IEventRepository,
        budget_repo: IBudgetLineRepository,
        checklist_item_repo: IChecklistItemRepository,
        vendor_assignment_repo: IVendorAssignmentRepository,
    ):
        self.event_repo = event_repo
        self.budget_repo = budget_repo
        self.checklist_item_repo = checklist_item_repo
        self.vendor_assignment_repo = vendor_assignment_repo

    def get_dashboard_summary(self, actor_id) -> DashboardSummaryDTO:
        """Aggregate dashboard data for the authenticated planner.

        Authorization: only the event owner's events are included.
        The planner scope is derived from actor_id — no caller-supplied
        planner_id is accepted.
        """
        events = self.event_repo.list_by_planner(actor_id)
        event_dtos = [to_event_dto(e) for e in events]

        total_estimated = 0.0
        total_actual = 0.0
        total_open = 0

        for event in events:
            est, act = self.budget_repo.sum_costs_by_event(event.id)
            total_estimated += est
            total_actual += act
            total_items, completed = self.checklist_item_repo.count_by_event(
                event.id
            )
            total_open += total_items - completed

        budget_usage = (
            (total_actual / total_estimated * 100) if total_estimated > 0 else 0.0
        )

        sorted_events = sorted(event_dtos, key=lambda x: x.event_date)

        vendors_linked = self.vendor_assignment_repo.count_distinct_vendors_by_planner(
            actor_id
        )

        # Batch-compute vendor counts for upcoming events.
        upcoming_ids = [e.id for e in sorted_events[:3]]
        vendors_counts = self.vendor_assignment_repo.count_by_events(upcoming_ids)

        return DashboardSummaryDTO(
            active_events_count=len(event_dtos),
            open_tasks_count=total_open,
            budget_usage_percent=round(budget_usage, 1),
            vendors_linked_count=vendors_linked,
            upcoming_events=sorted_events[:3],
            recent_tasks=[],
            vendors_counts=vendors_counts,
        )
