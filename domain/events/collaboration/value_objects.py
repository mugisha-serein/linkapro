"""Value objects for the collaboration aggregate.

Supported collaboration roles:
  - CO_PLANNER: full read/write access to the event workspace
  - VENDOR: read-only access (vendor portal)

Ownership is determined by Event.planner_id — it is NEVER a collaboration
role.  A collaboration must NEVER transfer ownership.
"""

from enum import Enum


class CollaboratorRole(str, Enum):
    CO_PLANNER = "co_planner"
    VENDOR = "vendor"

    @classmethod
    def valid_roles(cls) -> frozenset[str]:
        """Return the set of allowed role values.

        This is the single source of truth for which roles the API accepts.
        Any role not in this set must be rejected at the command boundary.
        """
        return frozenset({r.value for r in cls})


class InvitationStatus(str, Enum):
    """Lifecycle status of a collaboration invitation.

    States:  PENDING → ACCEPTED | DECLINED | EXPIRED | REVOKED

    Only PENDING invitations can be acted upon (accepted, declined, revoked).
    Terminal states (ACCEPTED, DECLINED, EXPIRED, REVOKED) are immutable.
    """

    PENDING = "pending"
    ACCEPTED = "accepted"
    DECLINED = "declined"
    EXPIRED = "expired"
    REVOKED = "revoked"


class CollaborationStatus(str, Enum):
    """Status of an active collaboration relationship.

    A collaboration represents the ACTIVE relationship between a
    user/vendor and an event.  When removed, the collaboration
    record is soft-deleted (is_active=False, removed_at set).

    States:  ACTIVE | REMOVED

    A removed collaborator must immediately lose access.
    """

    ACTIVE = "active"
    REMOVED = "removed"


# ── Capability-based authorization ──────────────────────────────────
#
# The APPLICATION authorization layer is authoritative.
# Every command handler MUST verify the actor has the required
# capability before performing any mutation.
#
# Capabilities are fine-grained permissions mapped from roles.
# The OWNER role is not a CollaboratorRole — it is derived from
# Event.planner_id.  Owners always have ALL capabilities.


class Capability(str, Enum):
    """Fine-grained permission that can be checked by command handlers.

    Each capability represents a specific action or access level.
    Roles are mapped to capabilities via ROLE_CAPABILITIES.
    The event owner (planner) implicitly has ALL capabilities.
    """

    # Read access
    VIEW_EVENT = "view_event"
    VIEW_VENDOR_EVENT_DETAILS = "view_vendor_event_details"
    VIEW_TIMELINE = "view_timeline"

    # Write access — event data
    EDIT_EVENT = "edit_event"
    MANAGE_LIFECYCLE = "manage_lifecycle"  # complete, cancel, archive

    # Write access — sub-resources
    MANAGE_CHECKLIST = "manage_checklist"
    EDIT_CHECKLISTS = "edit_checklists"
    MANAGE_GUESTS = "manage_guests"
    EDIT_GUESTS = "edit_guests"
    MANAGE_BUDGET = "manage_budget"
    EDIT_BUDGET = "edit_budget"
    MANAGE_TIMELINE = "manage_timeline"
    MANAGE_WORKSPACE = "manage_workspace"

    # Destructive operations
    DELETE_EVENT = "delete_event"
    RESTORE_EVENT = "restore_event"
    CLONE_EVENT = "clone_event"

    # Collaboration management
    MANAGE_COLLABORATORS = "manage_collaborators"
    SEND_INVITATION = "send_invitation"

    @classmethod
    def all_capabilities(cls) -> frozenset["Capability"]:
        """Return the set of all defined capabilities."""
        return frozenset(cls)


# ── Role → Capability mapping ──────────────────────────────────────
#
# This is the SINGLE SOURCE OF TRUTH for what each role can do.
# To add a new capability, add it to the Capability enum and
# update this mapping.  The owner always has ALL capabilities
# (checked via ``actor_has_capability`` before this map is consulted).

ROLE_CAPABILITIES: dict[CollaboratorRole, frozenset[Capability]] = {
    CollaboratorRole.CO_PLANNER: frozenset({
        Capability.VIEW_EVENT,
        Capability.EDIT_EVENT,
        Capability.MANAGE_CHECKLIST,
        Capability.EDIT_CHECKLISTS,
        Capability.MANAGE_GUESTS,
        Capability.EDIT_GUESTS,
        Capability.EDIT_BUDGET,
        Capability.MANAGE_TIMELINE,
    }),
    CollaboratorRole.VENDOR: frozenset({
        Capability.VIEW_EVENT,
        Capability.VIEW_VENDOR_EVENT_DETAILS,
        Capability.VIEW_TIMELINE,
    }),
}

# Capabilities that ONLY the owner has (never granted to collaborators).
# Defence-in-depth: even if a role mapping is accidentally extended,
# these remain owner-only.
_OWNER_ONLY_CAPABILITIES: frozenset[Capability] = frozenset({
    Capability.DELETE_EVENT,
    Capability.RESTORE_EVENT,
    Capability.CLONE_EVENT,
    Capability.MANAGE_COLLABORATORS,
    Capability.MANAGE_LIFECYCLE,
    Capability.MANAGE_WORKSPACE,
    Capability.SEND_INVITATION,
    Capability.MANAGE_BUDGET,
})


def get_role_capabilities(role: CollaboratorRole) -> frozenset[Capability]:
    """Return the capabilities granted to a given role."""
    return ROLE_CAPABILITIES.get(role, frozenset())


def actor_has_capability(
    *,
    capability: Capability,
    is_owner: bool,
    collaborator_role: CollaboratorRole | None = None,
) -> bool:
    """Check if an actor has a specific capability.

    The event owner (planner) always has ALL capabilities.
    For collaborators, capabilities are determined by the role mapping.

    Defence-in-depth: owner-only capabilities are never granted to
    collaborators, even if a role mapping is accidentally extended.

    Parameters
    ----------
    capability:
        The capability to check.
    is_owner:
        True if the actor is the event planner (owner).
    collaborator_role:
        The actor's collaborator role, or None if they are not a collaborator.
    """
    if is_owner:
        return True
    if collaborator_role is None:
        return False
    # Defence-in-depth: owner-only capabilities are never granted
    # to any collaborator role, regardless of the role mapping.
    if capability in _OWNER_ONLY_CAPABILITIES:
        return False
    capabilities = get_role_capabilities(collaborator_role)
    return capability in capabilities
