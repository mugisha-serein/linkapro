"""Output serializers for all event API responses.

Replaces the previous split across dto_serializers.py and inline functions
in workspace_views.py.  All response formatting goes through this module.
"""

from django.conf import settings as django_settings
from django.db.models import Count

from interface.events.models import EventVendorAssignment

# ---------------------------------------------------------------------------
# DTO serializers — application-layer DTOs → dicts
# ---------------------------------------------------------------------------


def serialize_event_dto(dto, vendors_counts=None):
    """Serialize an EventDTO to a response dict.

    Args:
        dto: The application-layer EventDTO.
        vendors_counts: Optional pre-fetched vendor counts dict keyed by event ID.
    """
    vendors_counts = vendors_counts or {}
    return {
        "id": str(dto.id),
        "planner_id": str(dto.planner_id),
        "name": dto.name,
        "event_type": dto.event_type,
        "event_date": dto.event_date.isoformat(),
        "venue": dto.venue,
        "country": dto.country,
        "currency": dto.currency or getattr(django_settings, "DEFAULT_CURRENCY", "RWF"),
        "expected_guests": dto.expected_guests,
        "total_budget": str(dto.total_budget),
        "status": dto.status,
        "is_deleted": dto.is_deleted,
        "created_at": dto.created_at.isoformat(),
        "updated_at": dto.updated_at.isoformat(),
        "vendors_count": vendors_counts.get(dto.id, getattr(dto, "vendors_count", 0)),
        "progress_percent": getattr(dto, "progress_percent", 0.0),
    }


def serialize_checklist_dto(dto):
    return {
        "id": str(dto.id),
        "event_id": str(dto.event_id),
        "name": dto.name,
        "due_date": dto.due_date.isoformat()
        if getattr(dto, "due_date", None)
        else None,
        "priority": getattr(dto, "priority", "medium"),
        "assigned_to": getattr(dto, "assigned_to", None),
        "category": getattr(dto, "category", "other"),
        "status": getattr(dto, "status", "pending"),
        "completed_at": (
            dto.completed_at.isoformat() if getattr(dto, "completed_at", None) else None
        ),
        "completed_by": str(dto.completed_by) if getattr(dto, "completed_by", None) else None,
        "is_deleted": getattr(dto, "is_deleted", False),
        "created_at": getattr(dto, "created_at", None) and dto.created_at.isoformat(),
        "updated_at": getattr(dto, "updated_at", None) and dto.updated_at.isoformat(),
    }


def serialize_checklist_item_dto(dto):
    return {
        "id": str(dto.id),
        "checklist_id": str(dto.checklist_id),
        "description": dto.description,
        "status": dto.status,
        "due_date": dto.due_date.isoformat() if dto.due_date else None,
        "assigned_to": dto.assigned_to,
        "order": dto.order,
        "created_at": getattr(dto, "created_at", None) and dto.created_at.isoformat(),
        "updated_at": getattr(dto, "updated_at", None) and dto.updated_at.isoformat(),
    }


def serialize_budget_line_dto(dto):
    return {
        "id": str(dto.id),
        "event_id": str(dto.event_id),
        "category": dto.category,
        "description": dto.description,
        "estimated_cost": str(dto.estimated_cost),
        "actual_cost": str(dto.actual_cost) if dto.actual_cost is not None else None,
        "currency": getattr(dto, "currency", "") or None,
        "notes": dto.notes,
        "created_at": getattr(dto, "created_at", None) and dto.created_at.isoformat(),
        "updated_at": getattr(dto, "updated_at", None) and dto.updated_at.isoformat(),
    }


def serialize_guest_dto(dto):
    return {
        "id": str(dto.id),
        "event_id": str(dto.event_id),
        "full_name": dto.full_name,
        "email": dto.email,
        "phone": dto.phone,
        "rsvp_status": dto.rsvp_status,
        "dietary_restrictions": dto.dietary_restrictions,
        "plus_one": dto.plus_one,
        "table_assignment": dto.table_assignment,
        "notes": dto.notes,
        "created_at": getattr(dto, "created_at", None) and dto.created_at.isoformat(),
        "updated_at": getattr(dto, "updated_at", None) and dto.updated_at.isoformat(),
    }


def serialize_timeline_block_dto(dto):
    return {
        "id": str(dto.id),
        "event_id": str(dto.event_id),
        "title": dto.title,
        "start_time": dto.start_time.isoformat(),
        "end_time": dto.end_time.isoformat(),
        "description": dto.description,
        "location": dto.location,
        "order": dto.order,
        "created_at": getattr(dto, "created_at", None) and dto.created_at.isoformat(),
        "updated_at": getattr(dto, "updated_at", None) and dto.updated_at.isoformat(),
    }


def serialize_event_vendor_assignment(assignment: EventVendorAssignment):
    return {
        "id": str(assignment.id),
        "event_id": str(assignment.event_id),
        "vendor_id": str(assignment.vendor_id),
        "business_name": assignment.vendor.business_name,
        "vendor_name": assignment.vendor.business_name,
        "category": assignment.vendor.category,
        "service_area": assignment.vendor.service_area,
        "status": assignment.status,
        "notes": assignment.notes,
        "created_at": assignment.created_at.isoformat()
        if assignment.created_at
        else None,
        "updated_at": assignment.updated_at.isoformat()
        if assignment.updated_at
        else None,
    }


def serialize_dashboard_summary_dto(dto):
    vendors_counts = _vendors_counts_for_events([e.id for e in dto.upcoming_events])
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


# ---------------------------------------------------------------------------
# Workspace serializers — model instances → dicts
# ---------------------------------------------------------------------------


def serialize_activity(item):
    return {
        "id": str(item.id),
        "action": item.action,
        "entity_type": item.entity_type,
        "entity_id": str(item.entity_id) if item.entity_id else None,
        "details": item.details,
        "actor_name": " ".join(
            filter(None, (item.actor.first_name, item.actor.last_name))
        ).strip()
        if item.actor
        else None,
        "created_at": item.created_at.isoformat(),
    }


def serialize_vendor(vendor):
    from interface.vendors.models import ServicePackage

    package = (
        vendor.packages.filter(
            is_deleted=False,
            is_active=True,
            approval_status=ServicePackage.ApprovalStatus.APPROVED,
        )
        .order_by("price")
        .first()
    )
    return {
        "id": str(vendor.id),
        "business_name": vendor.business_name,
        "category": vendor.category,
        "service_area": vendor.service_area,
        "starting_price": str(package.price) if package else None,
        "currency": package.currency
        if package
        else getattr(django_settings, "DEFAULT_CURRENCY", "RWF"),
    }


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _vendors_counts_for_events(event_ids: list) -> dict:
    """Batch-compute vendor assignment counts for a list of event IDs."""
    if not event_ids:
        return {}
    rows = (
        EventVendorAssignment.objects.filter(event_id__in=event_ids)
        .values("event_id")
        .annotate(vendor_count=Count("id"))
    )
    return {row["event_id"]: row["vendor_count"] for row in rows}
