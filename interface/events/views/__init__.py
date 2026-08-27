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
from interface.events.views.collaborators import (
    CollaborationInvitationAcceptView,
    CollaborationInvitationCancelView,
    CollaborationInvitationDeclineView,
    CollaborationInvitationResendView,
    EventCollaboratorDetailView,
    EventCollaboratorListView,
)
from interface.events.views.events import (
    BudgetLineDetailView,
    BudgetLineListCreateView,
    ChecklistCompleteView,
    ChecklistDetailView,
    ChecklistItemDetailView,
    ChecklistItemListCreateView,
    ChecklistListCreateView,
    DashboardSummaryView,
    EventArchiveView,
    EventBulkStatusTransitionView,
    EventCancelView,
    EventCloneView,
    EventCompleteView,
    EventDetailView,
    EventListCreateView,
    EventRestoreView,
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
    VendorPortalEventTimelineView,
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
    "ChecklistCompleteView",
    "ChecklistDetailView",
    "ChecklistItemDetailView",
    "ChecklistItemListCreateView",
    "ChecklistListCreateView",
    "DashboardSummaryView",
    # workspace
    "EventActivityView",
    "EventArchiveView",
    "EventBudgetItemDetailView",
    "EventBudgetItemListView",
    "EventBulkStatusTransitionView",
    "EventCancelView",
    # clone
    "EventCloneView",
    "EventCompleteView",
    # collaborators
    "CollaborationInvitationAcceptView",
    "CollaborationInvitationCancelView",
    "CollaborationInvitationDeclineView",
    "CollaborationInvitationResendView",
    "EventCollaboratorDetailView",
    "EventCollaboratorListView",
    "EventDetailView",
    "EventDocumentDetailView",
    "EventDocumentExportView",
    "EventDocumentListView",
    "EventListCreateView",
    "EventQuestionAnswerDetailView",
    "EventQuestionAnswerListView",
    "EventRestoreView",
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
    "VendorPortalEventTimelineView",
    "WorkspaceUpgradeStatusView",
    "WorkspaceUpgradeView",
    "_vendors_counts_for_events",
    "paginate",
    "paginated_response",
]
