"""
Workspace view package — focused modules by responsibility.

Each module owns one clear concern:
    summary.py      — workspace summary/dashboard
    stages.py       — stage detail views
    crud.py         — generic workspace collection/detail CRUD
    recommendations.py — vendor recommendation queries
    activity.py     — activity log
    export.py       — document export
    upgrade.py      — workspace upgrade/migration
"""

from interface.events.views.workspace.summary import EventWorkspaceView  # noqa: F401
from interface.events.views.workspace.stages import EventStageDetailView  # noqa: F401
from interface.events.views.workspace.crud import (  # noqa: F401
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
from interface.events.views.workspace.recommendations import (  # noqa: F401
    EventVendorRecommendationView,
)
from interface.events.views.workspace.activity import EventActivityView  # noqa: F401
from interface.events.views.workspace.export import EventDocumentExportView  # noqa: F401
from interface.events.views.workspace.upgrade import (  # noqa: F401
    WorkspaceUpgradeStatusView,
    WorkspaceUpgradeView,
)
