"""Centralized authorization for event planning commands.

Every command handler MUST call one of these functions before performing
any mutation.  This prevents the "forgot to add the check in the ninth
handler" failure mode.

Authorization rules:
  - Event owner (planner_id == actor_id) can do everything.
  - co_planner collaborators can do everything except delete the event.
  - vendor_read collaborators can only read (any mutation is rejected).
  - No other roles exist today; add them here when they appear.
"""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from domain.events.collaboration.value_objects import CollaboratorRole

if TYPE_CHECKING:
    from domain.events.collaboration.interfaces import CollaboratorRepository
    from domain.events.event.interfaces import IEventRepository


class AuthorizationError(Exception):
    """Raised when the actor is not permitted to perform the requested action."""


def require_owner(
    *,
    event_planner_id: uuid.UUID,
    actor_id: uuid.UUID,
) -> None:
    """Require the actor to be the event owner (planner)."""
    if event_planner_id != actor_id:
        raise AuthorizationError("Only the event owner can perform this action.")


def require_owner_or_co_planner(
    *,
    event_planner_id: uuid.UUID,
    actor_id: uuid.UUID,
    actor_role: CollaboratorRole | None = None,
) -> None:
    """Require the actor to be the owner or a co_planner collaborator.

    Parameters
    ----------
    event_planner_id:
        The UUID of the event owner (planner).
    actor_id:
        The UUID of the user performing the action.
    actor_role:
        The collaborator role of the actor on this event, or None if the
        actor is the owner (not stored as a collaborator row).
    """
    if event_planner_id == actor_id:
        return  # owner can do everything
    if actor_role == CollaboratorRole.CO_PLANNER:
        return  # co_planner can do most things
    raise AuthorizationError(
        "You do not have permission to perform this action. "
        "Only the event owner or a co_planner collaborator can proceed."
    )


def _resolve_actor_role(
    collaborator_repo: "CollaboratorRepository | None",
    event_id: uuid.UUID,
    actor_id: uuid.UUID,
) -> CollaboratorRole | None:
    """Look up the actor's collaborator role on the event, if any."""
    if collaborator_repo is None:
        return None
    collab = collaborator_repo.get_by_event_and_user(event_id, actor_id)
    if collab and collab.is_active:
        return collab.role
    return None


def require_write_access_for_event(
    *,
    event_repo: "IEventRepository",
    event_id: uuid.UUID,
    actor_id: uuid.UUID,
    collaborator_repo: "CollaboratorRepository | None" = None,
) -> None:
    """Verify the actor has write access (owner or co_planner) on the event.

    Resolves the event and the actor's collaborator role, then delegates
    to ``require_owner_or_co_planner``.  This is the single canonical
    helper that all command handlers should use for write authorization.
    """
    from domain.events.event.errors import EventNotFound

    event = event_repo.get_by_id(event_id)
    if not event:
        raise EventNotFound("Event not found")
    actor_role = _resolve_actor_role(collaborator_repo, event_id, actor_id)
    require_owner_or_co_planner(
        event_planner_id=event.planner_id,
        actor_id=actor_id,
        actor_role=actor_role,
    )


def require_owner_for_event(
    *,
    event_repo: "IEventRepository",
    event_id: uuid.UUID,
    actor_id: uuid.UUID,
) -> None:
    """Verify the actor is the event owner (stricter than write access).

    Used for destructive operations like deleting an event, guest, checklist,
    budget line, or timeline block.
    """
    from domain.events.event.errors import EventNotFound

    event = event_repo.get_by_id(event_id)
    if not event:
        raise EventNotFound("Event not found")
    require_owner(event_planner_id=event.planner_id, actor_id=actor_id)
