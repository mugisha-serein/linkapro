"""Event views — organized by subdomain.

All view classes are re-exported here so existing
``from interface.events.views import ...`` statements continue to work.
"""

from interface.events.views.admin import (
    EventTypeConfigAdminListView,
    EventTypeConfigDetailView,
    EventTypeConfigListView,
)
from interface.events.views.base import (
    PlannerWorkspaceView,
    paginate,
    paginated_response,
)
from interface.events.views.clone import EventCloneView
from interface.events.views.collaborators import (
    EventCollaboratorDetailView,
    EventCollaboratorListView,
)
from interface.events.views.events import (
    BudgetLineDetailView,
    BudgetLineListCreateView,
    ChecklistItemDetailView,
    ChecklistItemListCreateView,
    ChecklistListCreateView,
    DashboardSummaryView,
    EventBulkStatusTransitionView,
    EventDetailView,
    EventListCreateView,
    EventStatusTransitionView,
    EventVendorAssignmentDetailView,
    EventVendorAssignmentListCreateView,
    GuestDetailView,
    GuestListCreateView,
    TimelineBlockDetailView,
    TimelineBlockListCreateView,
    _vendors_counts_for_events,
)
from interface.events.views.invitations import (
    GuestInvitationStatusView,
    GuestRsvpSummaryView,
    GuestSendBulkInvitationsView,
    GuestSendBulkRemindersView,
    GuestSendInvitationView,
    GuestSendReminderView,
)
from interface.events.views.vendor_portal import (
    VendorPortalEventDetailView,
    VendorPortalEventListView,
)
from interface.events.views.workspace import (
    EventActivityView,
    EventBudgetItemDetailView,
    EventBudgetItemListView,
    EventDocumentDetailView,
    EventDocumentExportView,
    EventDocumentListView,
    EventQuestionAnswerDetailView,
    EventQuestionAnswerListView,
    EventStageDetailView,
    EventTaskDetailView,
    EventTaskListView,
    EventTimelineItemDetailView,
    EventTimelineItemListView,
    EventVendorRecommendationView,
    EventVendorRequirementDetailView,
    EventVendorRequirementListView,
    EventWorkspaceView,
    WorkspaceUpgradeStatusView,
    WorkspaceUpgradeView,
)

__all__ = [
    # events
    "BudgetLineDetailView",
    "BudgetLineListCreateView",
    "ChecklistItemDetailView",
    "ChecklistItemListCreateView",
    "ChecklistListCreateView",
    "DashboardSummaryView",
    # workspace
    "EventActivityView",
    "EventBudgetItemDetailView",
    "EventBudgetItemListView",
    "EventBulkStatusTransitionView",
    # clone
    "EventCloneView",
    # collaborators
    "EventCollaboratorDetailView",
    "EventCollaboratorListView",
    "EventDetailView",
    "EventDocumentDetailView",
    "EventDocumentExportView",
    "EventDocumentListView",
    "EventListCreateView",
    "EventQuestionAnswerDetailView",
    "EventQuestionAnswerListView",
    "EventStageDetailView",
    "EventStatusTransitionView",
    "EventTaskDetailView",
    "EventTaskListView",
    "EventTimelineItemDetailView",
    "EventTimelineItemListView",
    # admin
    "EventTypeConfigAdminListView",
    "EventTypeConfigDetailView",
    "EventTypeConfigListView",
    "EventVendorAssignmentDetailView",
    "EventVendorAssignmentListCreateView",
    "EventVendorRecommendationView",
    "EventVendorRequirementDetailView",
    "EventVendorRequirementListView",
    "EventWorkspaceView",
    "GuestDetailView",
    # invitations
    "GuestInvitationStatusView",
    "GuestListCreateView",
    "GuestRsvpSummaryView",
    "GuestSendBulkInvitationsView",
    "GuestSendBulkRemindersView",
    "GuestSendInvitationView",
    "GuestSendReminderView",
    # base
    "PlannerWorkspaceView",
    "TimelineBlockDetailView",
    "TimelineBlockListCreateView",
    # vendor_portal
    "VendorPortalEventDetailView",
    "VendorPortalEventListView",
    "WorkspaceUpgradeStatusView",
    "WorkspaceUpgradeView",
    "_vendors_counts_for_events",
    "paginate",
    "paginated_response",
]
