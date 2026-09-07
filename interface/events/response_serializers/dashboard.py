"""Dashboard response serialization."""
from interface.events.response_serializers.event import serialize_event_dto
from interface.events.response_serializers.checklists import serialize_checklist_item_dto


def serialize_dashboard_summary_dto(dto):
    # Use pre-computed vendor counts from the DTO (provided by Application layer).
    vendors_counts = getattr(dto, "vendors_counts", None) or {}
    return {
        "active_events_count": dto.active_events_count,
        "open_tasks_count": dto.open_tasks_count,
        "budget_usage_percent": dto.budget_usage_percent,
        "vendors_linked_count": dto.vendors_linked_count,
        "upcoming_events": [
            serialize_event_dto(e, vendors_counts) for e in dto.upcoming_events
        ],
        "recent_tasks": [serialize_checklist_item_dto(t) for t in dto.recent_tasks],
    }
