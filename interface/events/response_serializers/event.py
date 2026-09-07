"""Event response serialization."""
from django.conf import settings as django_settings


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
