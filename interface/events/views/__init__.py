"""
Events interface views.

Compatibility re-export surface. All view implementations live in focused modules.
"""
from interface.events.views.event_crud import EventListCreateView, EventDetailView
from interface.events.views.event_lifecycle import (
    EventCompleteView,
    EventCancelView,
    EventArchiveView,
    EventRestoreView,
    EventStatusTransitionView,
    EventBulkStatusTransitionView,
)
from interface.events.views.event_clone import EventCloneView
from interface.events.views.dashboard import DashboardSummaryView
from interface.events.views.checklists import (
    ChecklistListCreateView,
    ChecklistItemListCreateView,
    ChecklistItemDetailView,
    ChecklistDetailView,
    ChecklistCompleteView,
)
from interface.events.views.budget import (
    BudgetLineListCreateView,
    BudgetLineDetailView,
)
from interface.events.views.guests import (
    GuestListCreateView,
    GuestDetailView,
)
from interface.events.views.timeline import (
    TimelineBlockListCreateView,
    TimelineBlockDetailView,
)
from interface.events.views.vendor_assignments import (
    EventVendorAssignmentListCreateView,
    EventVendorAssignmentDetailView,
)
# Pre-existing modules (not part of this split)
from interface.events.views.collaborators import (
    EventCollaboratorListView,
    EventCollaboratorDetailView,
    CollaborationInvitationAcceptView,
    CollaborationInvitationDeclineView,
    CollaborationInvitationCancelView,
    CollaborationInvitationResendView,
)
from interface.events.views.invitations import (
    GuestSendInvitationView,
    GuestSendBulkInvitationsView,
    GuestSendReminderView,
    GuestSendBulkRemindersView,
    GuestRsvpSummaryView,
    GuestInvitationStatusView,
)
from interface.events.views.vendor_portal import (
    VendorPortalEventListView,
    VendorPortalEventDetailView,
    VendorPortalEventTimelineView,
)
from interface.events.views.workspace.summary import EventWorkspaceView
from interface.events.views.workspace.stages import EventStageDetailView
from interface.events.views.workspace.crud import (
    EventTaskListView,
    EventTaskDetailView,
    EventBudgetItemListView,
    EventBudgetItemDetailView,
    EventVendorRequirementListView,
    EventVendorRequirementDetailView,
    EventQuestionAnswerListView,
    EventQuestionAnswerDetailView,
    EventTimelineItemListView,
    EventTimelineItemDetailView,
    EventDocumentListView,
    EventDocumentDetailView,
)
from interface.events.views.workspace.recommendations import EventVendorRecommendationView
from interface.events.views.workspace.activity import EventActivityView
from interface.events.views.workspace.export import EventDocumentExportView
from interface.events.views.workspace.upgrade import (
    WorkspaceUpgradeStatusView,
    WorkspaceUpgradeView,
)
from interface.events.views.admin import (
    EventTypeConfigListView,
    EventTypeConfigDetailView,
    EventTypeConfigAdminListView,
)

__all__ = [
    # CRUD
    "EventListCreateView",
    "EventDetailView",
    # Lifecycle
    "EventCompleteView",
    "EventCancelView",
    "EventArchiveView",
    "EventRestoreView",
    "EventStatusTransitionView",
    "EventBulkStatusTransitionView",
    # Clone
    "EventCloneView",
    # Dashboard
    "DashboardSummaryView",
    # Checklists
    "ChecklistListCreateView",
    "ChecklistItemListCreateView",
    "ChecklistItemDetailView",
    "ChecklistDetailView",
    "ChecklistCompleteView",
    # Budget
    "BudgetLineListCreateView",
    "BudgetLineDetailView",
    # Guests
    "GuestListCreateView",
    "GuestDetailView",
    # Timeline
    "TimelineBlockListCreateView",
    "TimelineBlockDetailView",
    # Vendor Assignments
    "EventVendorAssignmentListCreateView",
    "EventVendorAssignmentDetailView",
    # Collaborators
    "EventCollaboratorListView",
    "EventCollaboratorDetailView",
    "CollaborationInvitationAcceptView",
    "CollaborationInvitationDeclineView",
    "CollaborationInvitationCancelView",
    "CollaborationInvitationResendView",
    # Invitations
    "GuestSendInvitationView",
    "GuestSendBulkInvitationsView",
    "GuestSendReminderView",
    "GuestSendBulkRemindersView",
    "GuestRsvpSummaryView",
    "GuestInvitationStatusView",
    # Vendor Portal
    "VendorPortalEventListView",
    "VendorPortalEventDetailView",
    "VendorPortalEventTimelineView",
    # Workspace
    "EventWorkspaceView",
    "EventStageDetailView",
    "EventTaskListView",
    "EventTaskDetailView",
    "EventBudgetItemListView",
    "EventBudgetItemDetailView",
    "EventVendorRequirementListView",
    "EventVendorRequirementDetailView",
    "EventQuestionAnswerListView",
    "EventQuestionAnswerDetailView",
    "EventTimelineItemListView",
    "EventTimelineItemDetailView",
    "EventDocumentListView",
    "EventDocumentDetailView",
    "EventDocumentExportView",
    "EventActivityView",
    "EventVendorRecommendationView",
    "WorkspaceUpgradeStatusView",
    "WorkspaceUpgradeView",
    # Admin
    "EventTypeConfigListView",
    "EventTypeConfigDetailView",
    "EventTypeConfigAdminListView",
]
