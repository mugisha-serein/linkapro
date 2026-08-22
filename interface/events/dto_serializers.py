"""DTO serializer functions for event-planning API responses.

These functions convert application-layer DTOs and model instances into
plain dicts suitable for DRF Response.  They are used by the DRF views
in ``views.py`` and ``workspace_views.py``.
"""

from django.conf import settings as django_settings

from interface.events.models import Event, EventVendorAssignment


def serialize_event_dto(dto, vendors_counts=None):
    vendors_counts = vendors_counts or {}
    return {
        "id": str(dto.id),
        "planner_id": str(dto.planner_id),
        "name": dto.name,
        "event_type": dto.event_type,
        "event_date": dto.event_date.isoformat(),
        "venue": dto.venue,
        "expected_guests": dto.expected_guests,
        "total_budget": str(dto.total_budget),
        "currency": getattr(dto, "currency", None)
        or Event.objects.filter(id=dto.id).values_list("currency", flat=True).first()
        or getattr(django_settings, "DEFAULT_CURRENCY", "RWF"),
        "country": getattr(dto, "country", None)
        or Event.objects.filter(id=dto.id).values_list("country", flat=True).first(),
        "status": getattr(dto, "status", Event.Status.ACTIVE),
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
        "created_at": getattr(dto, "created_at", None).isoformat()
        if getattr(dto, "created_at", None)
        else None,
        "updated_at": getattr(dto, "updated_at", None).isoformat()
        if getattr(dto, "updated_at", None)
        else None,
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
        "created_at": dto.created_at.isoformat() if dto.created_at else None,
        "updated_at": dto.updated_at.isoformat() if dto.updated_at else None,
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
        "created_at": getattr(dto, "created_at", None).isoformat()
        if getattr(dto, "created_at", None)
        else None,
        "updated_at": getattr(dto, "updated_at", None).isoformat()
        if getattr(dto, "updated_at", None)
        else None,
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
        "created_at": getattr(dto, "created_at", None).isoformat()
        if getattr(dto, "created_at", None)
        else None,
        "updated_at": getattr(dto, "updated_at", None).isoformat()
        if getattr(dto, "updated_at", None)
        else None,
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
        "created_at": getattr(dto, "created_at", None).isoformat()
        if getattr(dto, "created_at", None)
        else None,
        "updated_at": getattr(dto, "updated_at", None).isoformat()
        if getattr(dto, "updated_at", None)
        else None,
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


def _vendors_counts_for_events(event_ids: list) -> dict:
    """Batch-compute vendor assignment counts for a list of event IDs."""
    if not event_ids:
        return {}
    from django.db.models import Count

    rows = (
        EventVendorAssignment.objects.filter(event_id__in=event_ids)
        .values("event_id")
        .annotate(vendor_count=Count("id"))
    )
    return {row["event_id"]: row["vendor_count"] for row in rows}
