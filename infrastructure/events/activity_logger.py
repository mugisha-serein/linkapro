"""Django implementation of the ActivityLogPort.

Translates the Application-layer logging request into an EventActivityLog
database record.  This class belongs in Infrastructure because it owns
technical persistence — the Application layer never sees it.
"""

from __future__ import annotations

import logging
import uuid
from typing import Any

logger = logging.getLogger(__name__)


class DjangoActivityLogger:
    """Persist activity log entries via the EventActivityLog ORM model.

    Implements the ``ActivityLogPort`` defined in
    ``application.events.shared.ports``.  Wired into ``CloneEventHandler``
    (and any other Application handler that needs activity logging) from
    the composition root in ``interface.events.services``.
    """

    def log(
        self,
        *,
        event_id: uuid.UUID,
        actor_id: uuid.UUID | None,
        action: str,
        entity_type: str = "event",
        entity_id: uuid.UUID | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        """Create an EventActivityLog record in the database.

        Parameters mirror the ``ActivityLogPort`` contract.  The caller
        is responsible for ensuring this runs inside the correct UoW /
        transaction boundary.
        """
        from infrastructure.events.models import EventActivityLog

        try:
            EventActivityLog.objects.create(
                event_id=event_id,
                actor_id=actor_id,
                action=action,
                entity_type=entity_type,
                entity_id=entity_id,
                details=details or {},
            )
        except Exception:
            # Activity logging is audit infrastructure — a failure here
            # must not silently corrupt the clone's transaction.  The
            # caller's UoW will still roll back on exception.  We log
            # the technical detail for operators.
            logger.exception(
                "Failed to persist activity log: action=%s event_id=%s",
                action,
                event_id,
            )
            raise
