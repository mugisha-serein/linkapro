"""Infrastructure implementation of ActivityReadPort.

Reads activity log entries from the database so that Interface never
touches EventActivityLog directly.
"""

from __future__ import annotations

import uuid

from application.events.shared.ports import ActivityEntryData


class DjangoActivityReader:
    """Read activity log entries from the database.

    Implements ``application.events.shared.ports.ActivityReadPort``.
    Uses ``infrastructure.events.models`` — never ``interface.events.models``.
    """

    def get_recent_activity(
        self, event_id: uuid.UUID, *, limit: int = 100
    ) -> list[ActivityEntryData]:
        from infrastructure.events.models import EventActivityLog

        items = (
            EventActivityLog.objects.filter(event_id=event_id, is_archived=False)
            .select_related("actor")
            .order_by("-created_at")[:limit]
        )

        return [
            ActivityEntryData(
                id=item.id,
                action=item.action,
                entity_type=item.entity_type,
                entity_id=item.entity_id,
                details=item.details or {},
                actor_name=(
                    " ".join(
                        filter(None, (item.actor.first_name, item.actor.last_name))
                    ).strip()
                    if item.actor
                    else None
                ),
                created_at=item.created_at.isoformat(),
            )
            for item in items
        ]
