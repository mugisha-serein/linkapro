"""Canonical Event → EventDTO mapping.

This is the single authoritative location for mapping domain Event
entities to application DTOs.  All other code must use to_event_dto()
rather than maintaining duplicate mapping logic.
"""

from application.events.event.dtos import EventDTO
from domain.events.event.entity import Event


def to_event_dto(
    e: Event, vendors_count: int = 0, progress_percent: float = 0.0
) -> EventDTO:
    return EventDTO(
        id=e.id,
        planner_id=e.planner_id,
        name=e.name,
        event_type=e.event_type.value,
        event_date=e.event_date,
        venue=e.venue,
        country=e.country,
        currency=e.currency,
        expected_guests=e.expected_guests,
        total_budget=str(e.total_budget.amount),
        created_at=e.created_at,
        updated_at=e.updated_at,
        status=e.status.value,
        is_deleted=e.is_deleted,
        vendors_count=vendors_count,
        progress_percent=progress_percent,
    )
