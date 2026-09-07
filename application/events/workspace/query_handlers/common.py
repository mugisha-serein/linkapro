"""Shared helpers for workspace query handlers.

Centralizes OWNER-only authorization for workspace read operations.
"""

import uuid

from application.events.shared.authorization import require_owner_for_event
from domain.events.event.interfaces import IEventRepository


def require_owner_access(
    event_repo: IEventRepository,
    event_id: uuid.UUID,
    actor_id: uuid.UUID,
) -> None:
    """Enforce OWNER-only authorization for workspace reads.

    Workspace is OWNER-ONLY. Co-planners and vendors are explicitly denied.
    Uses the centralized Application authorization mechanism.
    """
    require_owner_for_event(
        event_repo=event_repo,
        event_id=event_id,
        actor_id=actor_id,
    )
