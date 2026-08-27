"""Collaboration aggregate.

Provides domain entities, value objects, errors, domain events, and repository
interfaces for managing event collaborators (co-planners, vendor-read access).

Key architectural separation:
  - INVITATION   = request to establish a collaboration (does NOT grant access)
  - COLLABORATION = active relationship between a user/vendor and an event
  - AUTHORIZATION = determines what the relationship is allowed to do

A PENDING invitation does NOT grant event access.
Only an accepted/active collaboration grants co-planner access.
"""

from domain.events.collaboration.entity import (
    Collaborator,
    CollaboratorAlreadyActive,
    CollaboratorAlreadyRemoved,
    CannotModifyInactiveCollaborator,
)
from domain.events.collaboration.errors import (
    CannotInviteOwner,
    CannotInviteSelf,
    CannotModifyOwner,
    CollaboratorAlreadyExists,
    CollaboratorError,
    CollaboratorNotFound,
    EventNotActiveForInvitations,
    InvalidCollaborator,
    OwnershipTransferAttempt,
)
from domain.events.collaboration.events import (
    CollaborationActivated,
    CollaborationReactivated,
    CollaborationRemoved,
    CollaboratorRoleChanged,
)
from domain.events.collaboration.interfaces import CollaboratorRepository
from domain.events.collaboration.invitation import (
    CollaboratorInvitation,
    InvitationAlreadyAccepted,
    InvitationAlreadyDeclined,
    InvitationExpired,
    InvitationNotFound,
    InvitationRevoked,
    DuplicateInvitationPending,
    VALID_TRANSITIONS,
    can_transition,
)
from domain.events.collaboration.invitation_events import (
    CollaborationInvitationAccepted,
    CollaborationInvitationDeclined,
    CollaborationInvitationExpired,
    CollaborationInvitationResent,
    CollaborationInvitationRevoked,
    CollaborationInvitationSent,
)
from domain.events.collaboration.invitation_interfaces import (
    CollaboratorInvitationRepository,
)
from domain.events.collaboration.value_objects import (
    CollaboratorRole,
    CollaborationStatus,
    Capability,
    ROLE_CAPABILITIES,
    get_role_capabilities,
    actor_has_capability,
)

__all__ = [
    "CannotInviteOwner",
    "CannotInviteSelf",
    "CannotModifyInactiveCollaborator",
    "CannotModifyOwner",
    "Collaborator",
    "CollaboratorAlreadyActive",
    "CollaboratorAlreadyExists",
    "CollaboratorAlreadyRemoved",
    "CollaboratorError",
    "CollaborationActivated",
    "CollaborationReactivated",
    "CollaboratorInvitation",
    "CollaboratorNotFound",
    "EventNotActiveForInvitations",
    "CollaborationRemoved",
    "CollaboratorRepository",
    "CollaboratorRole",
    "CollaborationStatus",
    "Capability",
    "ROLE_CAPABILITIES",
    "get_role_capabilities",
    "actor_has_capability",
    "CollaboratorRoleChanged",
    "CollaborationInvitationAccepted",
    "CollaborationInvitationDeclined",
    "CollaborationInvitationExpired",
    "CollaborationInvitationResent",
    "CollaborationInvitationRevoked",
    "CollaborationInvitationSent",
    "CollaboratorInvitationRepository",
    "DuplicateInvitationPending",
    "InvalidCollaborator",
    "InvitationAlreadyAccepted",
    "InvitationAlreadyDeclined",
    "InvitationRevoked",
    "InvitationExpired",
    "InvitationNotFound",
    "VALID_TRANSITIONS",
    "can_transition",
]
