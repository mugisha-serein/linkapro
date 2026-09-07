"""Template resolution — find the right template for an event.

This module owns:
- Loading the event from the database
- Resolving the template via registry → DB fallback
"""
from __future__ import annotations

import uuid

from django.db.models import Prefetch

from .template_registry import get_registry


def load_event(event_id: uuid.UUID):
    """Load a Django Event with planner prefetched.

    Returns the Event instance or None if not found.
    """
    from infrastructure.events.models import Event as DjangoEvent

    try:
        return DjangoEvent.objects.select_related("planner").get(id=event_id)
    except DjangoEvent.DoesNotExist:
        return None


def resolve_template(event, EventTemplate, EventStageTemplate):
    """Return the ``EventTemplate`` to use for *event*.

    Resolution order:
    1. Registry-based generator (code-defined template)
    2. Database template lookup (EventTemplate by event_type/country)
    """
    registry = get_registry()
    generator = registry.get(event.event_type, event.country)
    if generator is not None:
        template = generator(event)
        if template is not None:
            return template
        # Generator returned None — fall through to generic DB lookup.

    return (
        EventTemplate.objects.filter(
            event_type=event.event_type,
            country__iexact=event.country,
            is_active=True,
        )
        .prefetch_related(
            Prefetch(
                "stages",
                queryset=EventStageTemplate.objects.prefetch_related(
                    "tasks", "budget_items", "vendor_requirements", "questions",
                ).order_by("order"),
            )
        )
        .order_by("-version", "-updated_at")
        .first()
    )
