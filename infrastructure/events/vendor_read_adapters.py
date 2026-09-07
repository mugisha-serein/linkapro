"""Django implementations of the vendor read ports.

These adapters translate the Application-layer read requests into ORM
queries.  They return plain data containers defined in
``application.events.shared.ports`` — never Django models.

Authorization is NOT performed here.  The Application handler is
responsible for verifying the actor's vendor relationship before
calling these adapters.
"""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from application.events.shared.ports import (
    VendorEventData,
    VendorTimelineBlockData,
)

if TYPE_CHECKING:
    pass


class DjangoVendorEventReadAdapter:
    """Read vendor-safe event data via the Django ORM.

    Implements ``VendorEventReadPort``.  The Application handler calls
    ``get_vendor_visible_event(event_id)`` and receives a plain
    ``VendorEventData`` container.
    """

    def get_vendor_visible_event(
        self, event_id: uuid.UUID,
    ) -> VendorEventData | None:
        """Return raw event data for *event_id*, or None if not found/deleted."""
        from infrastructure.events.models import Event

        try:
            event = Event.objects.get(id=event_id, is_deleted=False)
        except Event.DoesNotExist:
            return None

        return VendorEventData(
            id=event.id,
            name=event.name,
            event_type=event.event_type,
            event_date=event.event_date,
            venue=event.venue,
            expected_guests=event.expected_guests,
            status=event.status,
            country=event.country,
            currency=event.currency,
        )


class DjangoVendorTimelineReadAdapter:
    """Read vendor-safe timeline data via the Django ORM.

    Implements ``VendorTimelineReadPort``.  The Application handler calls
    ``get_vendor_visible_timeline(event_id)`` and receives a list of plain
    ``VendorTimelineBlockData`` containers.
    """

    def get_vendor_visible_timeline(
        self, event_id: uuid.UUID,
    ) -> list[VendorTimelineBlockData]:
        """Return vendor-visible timeline blocks for *event_id*.

        Blocks are ordered by (order, start_time).  Returns an empty
        list if no blocks exist.
        """
        from infrastructure.events.models import TimelineBlock

        blocks = TimelineBlock.objects.filter(event_id=event_id).order_by(
            "order", "start_time"
        )

        return [
            VendorTimelineBlockData(
                id=b.id,
                title=b.title,
                start_time=b.start_time,
                end_time=b.end_time,
                description=b.description or "",
                location=b.location or "",
                order=b.order,
            )
            for b in blocks
        ]
