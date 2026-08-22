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

from domain.events.collaboration.value_objects import CollaboratorRole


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


def require_write_access(
    *,
    event_planner_id: uuid.UUID,
    actor_id: uuid.UUID,
    actor_role: CollaboratorRole | None = None,
) -> None:
    """Require the actor to have write access (owner, co_planner, or vendor_read for reads only).

    This is the gate for any mutating command.  vendor_read collaborators
    are explicitly denied write access.
    """
    if event_planner_id == actor_id:
        return  # owner
    if actor_role == CollaboratorRole.CO_PLANNER:
        return  # co_planner has write access
    if actor_role == CollaboratorRole.VENDOR_READ:
        raise AuthorizationError(
            "Vendor collaborators have read-only access and cannot modify event data."
        )
    raise AuthorizationError("You do not have permission to perform this action.")
