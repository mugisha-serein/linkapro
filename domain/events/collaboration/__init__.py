"""Collaboration aggregate.

Provides domain entities, value objects, errors, domain events, and repository
interfaces for managing event collaborators (co-planners, vendor-read access).
"""

from domain.events.collaboration.entity import Collaborator
from domain.events.collaboration.errors import (
    CannotInviteOwner,
    CannotInviteSelf,
    CannotModifyOwner,
    CollaboratorAlreadyExists,
    CollaboratorError,
    CollaboratorNotFound,
    InvalidCollaborator,
)
from domain.events.collaboration.events import (
    CollaboratorInvited,
    CollaboratorRemoved,
    CollaboratorRoleChanged,
)
from domain.events.collaboration.interfaces import CollaboratorRepository
from domain.events.collaboration.value_objects import CollaboratorRole

__all__ = [
    "CannotInviteOwner",
    "CannotInviteSelf",
    "CannotModifyOwner",
    "Collaborator",
    "CollaboratorAlreadyExists",
    "CollaboratorError",
    "CollaboratorInvited",
    "CollaboratorNotFound",
    "CollaboratorRemoved",
    "CollaboratorRepository",
    "CollaboratorRole",
    "CollaboratorRoleChanged",
    "InvalidCollaborator",
]
