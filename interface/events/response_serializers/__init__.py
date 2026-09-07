"""
Event response serializers — compatibility re-export surface.

All response formatting implementations live in focused modules.
This __init__.py preserves backward-compatible imports.
"""
from interface.events.response_serializers.event import serialize_event_dto
from interface.events.response_serializers.checklists import (
    serialize_checklist_dto,
    serialize_checklist_item_dto,
)
from interface.events.response_serializers.budget import serialize_budget_line_dto
from interface.events.response_serializers.guests import serialize_guest_dto
from interface.events.response_serializers.timeline import serialize_timeline_block_dto
from interface.events.response_serializers.vendor_assignments import (
    serialize_event_vendor_assignment,
)
from interface.events.response_serializers.dashboard import serialize_dashboard_summary_dto
from interface.events.response_serializers.workspace import (
    serialize_activity,
    serialize_vendor,
)

__all__ = [
    "serialize_event_dto",
    "serialize_checklist_dto",
    "serialize_checklist_item_dto",
    "serialize_budget_line_dto",
    "serialize_guest_dto",
    "serialize_timeline_block_dto",
    "serialize_event_vendor_assignment",
    "serialize_dashboard_summary_dto",
    "serialize_activity",
    "serialize_vendor",
]
