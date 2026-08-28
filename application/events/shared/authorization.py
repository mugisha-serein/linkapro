"""Centralized capability-based authorization for event planning commands.

The APPLICATION authorization layer is authoritative.  Every command
handler MUST call one of these functions before performing any mutation.

Authorization is capability-based:

  1. The event owner (planner) always has ALL capabilities.
  2. Collaborators have capabilities determined by their role.
  3. Capabilities are defined in the domain layer (Capability enum)
     and mapped from roles via ROLE_CAPABILITIES.
  4. Owner-only capabilities (DELETE_EVENT, RESTORE_EVENT,
     MANAGE_COLLABORATORS) are defence-in-depth — never granted
     to any collaborator role.

This replaces the previous scattered ``if role == ...`` checks with
a single, centralized policy that is easy to audit and extend.
"""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from domain.events.collaboration.value_objects import (
    Capability,
    CollaboratorRole,
    actor_has_capability,
)

if TYPE_CHECKING:
    from domain.events.collaboration.interfaces import CollaboratorRepository
    from domain.events.event.interfaces import IEventRepository


class AuthorizationError(Exception):
    """Raised when the actor is not permitted to perform the requested action."""


def _resolve_actor_context(
    *,
    event_planner_id: uuid.UUID,
    actor_id: uuid.UUID,
    collaborator_repo: "CollaboratorRepository | None" = None,
    event_id: uuid.UUID | None = None,
) -> tuple[bool, CollaboratorRole | None]:
    """Resolve whether the actor is the owner and their collaborator role.

    Returns:
        A tuple of (is_owner, collaborator_role).
    """
    is_owner = event_planner_id == actor_id
    collaborator_role = None

    if not is_owner and collaborator_repo is not None and event_id is not None:
        collab = collaborator_repo.get_by_event_and_user(event_id, actor_id)
        if collab and collab.is_active:
            collaborator_role = collab.role

    return is_owner, collaborator_role


def require_capability(
    *,
    capability: Capability,
    event_planner_id: uuid.UUID,
    actor_id: uuid.UUID,
    event_id: uuid.UUID,
    collaborator_repo: "CollaboratorRepository | None" = None,
) -> None:
    """Verify the actor has the required capability on the event.

    This is the SINGLE CANONICAL authorization check.  All command
    handlers should use this (or one of the convenience wrappers)
    before performing any mutation.

    Parameters
    ----------
    capability:
        The capability required for the operation.
    event_planner_id:
        The UUID of the event owner (planner).
    actor_id:
        The UUID of the user performing the action.
    event_id:
        The UUID of the event being accessed.
    collaborator_repo:
        Optional collaborator repository for role resolution.
    """
    is_owner, collaborator_role = _resolve_actor_context(
        event_planner_id=event_planner_id,
        actor_id=actor_id,
        collaborator_repo=collaborator_repo,
        event_id=event_id,
    )

    if not actor_has_capability(
        capability=capability,
        is_owner=is_owner,
        collaborator_role=collaborator_role,
    ):
        raise AuthorizationError(
            f"You do not have the '{capability.value}' permission "
            f"for this event."
        )


# ── Convenience wrappers ────────────────────────────────────────────
#
# These wrap require_capability for common patterns.  They resolve
# the event from the repository and then delegate to require_capability.


def require_write_access_for_event(
    *,
    event_repo: "IEventRepository",
    event_id: uuid.UUID,
    actor_id: uuid.UUID,
    collaborator_repo: "CollaboratorRepository | None" = None,
) -> None:
    """Verify the actor has EDIT_EVENT capability.

    Resolves the event and checks that the actor is the owner or
    a co_planner collaborator.  This is the single canonical helper
    for write authorization on event data.
    """
    from domain.events.event.errors import EventNotFound

    event = event_repo.get_by_id(event_id)
    if not event:
        raise EventNotFound("Event not found")

    require_capability(
        capability=Capability.EDIT_EVENT,
        event_planner_id=event.planner_id,
        actor_id=actor_id,
        event_id=event_id,
        collaborator_repo=collaborator_repo,
    )


def require_owner_for_event(
    *,
    event_repo: "IEventRepository",
    event_id: uuid.UUID,
    actor_id: uuid.UUID,
) -> None:
    """Verify the actor is the event owner.

    Used for destructive operations: delete, restore, manage collaborators.
    """
    from domain.events.event.errors import EventNotFound

    event = event_repo.get_by_id(event_id)
    if not event:
        raise EventNotFound("Event not found")

    if event.planner_id != actor_id:
        raise AuthorizationError("Only the event owner can perform this action.")


def require_owner(
    *,
    event_planner_id: uuid.UUID,
    actor_id: uuid.UUID,
) -> None:
    """Require the actor to be the event owner (planner).

    This is a simple check without event resolution — use when you
    already have the event's planner_id.
    """
    if event_planner_id != actor_id:
        raise AuthorizationError("Only the event owner can perform this action.")


def require_owner_or_co_planner(
    *,
    event_planner_id: uuid.UUID,
    actor_id: uuid.UUID,
    actor_role: CollaboratorRole | None = None,
) -> None:
    """Require the actor to be the owner or a co_planner collaborator.

    .. deprecated::
        This function does NOT verify that the collaboration is ACTIVE.
        It relies on the caller-supplied ``actor_role`` which may not
        reflect the actual collaboration state.  Use
        ``require_capability`` with an appropriate capability instead.

    Kept for backward compatibility during migration.
    """
    if event_planner_id == actor_id:
        return
    if actor_role == CollaboratorRole.CO_PLANNER:
        return
    raise AuthorizationError(
        "You do not have permission to perform this action. "
        "Only the event owner or a co_planner collaborator can proceed."
    )


def require_budget_access(
    *,
    event_repo: "IEventRepository",
    event_id: uuid.UUID,
    actor_id: uuid.UUID,
    collaborator_repo: "CollaboratorRepository | None" = None,
) -> None:
    """Verify the actor has EDIT_BUDGET capability.

    Resolves the event and checks that the actor is the owner or
    a co_planner collaborator with EDIT_BUDGET capability.
    """
    from domain.events.event.errors import EventNotFound

    event = event_repo.get_by_id(event_id)
    if not event:
        raise EventNotFound("Event not found")

    require_capability(
        capability=Capability.EDIT_BUDGET,
        event_planner_id=event.planner_id,
        actor_id=actor_id,
        event_id=event_id,
        collaborator_repo=collaborator_repo,
    )


def require_timeline_access(
    *,
    event_repo: "IEventRepository",
    event_id: uuid.UUID,
    actor_id: uuid.UUID,
    collaborator_repo: "CollaboratorRepository | None" = None,
) -> None:
    """Verify the actor has MANAGE_TIMELINE capability.

    Resolves the event and checks that the actor is the owner or
    a co_planner collaborator with MANAGE_TIMELINE capability.
    """
    from domain.events.event.errors import EventNotFound

    event = event_repo.get_by_id(event_id)
    if not event:
        raise EventNotFound("Event not found")

    require_capability(
        capability=Capability.MANAGE_TIMELINE,
        event_planner_id=event.planner_id,
        actor_id=actor_id,
        event_id=event_id,
        collaborator_repo=collaborator_repo,
    )
