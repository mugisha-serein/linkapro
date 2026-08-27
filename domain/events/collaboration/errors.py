"""Errors for the collaboration aggregate."""


class CollaboratorError(Exception):
    """Base error for collaborator operations."""


class InvalidCollaborator(CollaboratorError):
    """Raised when a collaborator has invalid data."""


class CannotInviteSelf(CollaboratorError):
    """Raised when a user tries to invite themselves."""


class CannotInviteOwner(CollaboratorError):
    """Raised when trying to invite the event owner."""


class CollaboratorAlreadyExists(CollaboratorError):
    """Raised when an active collaborator with the same user already exists."""


class CollaboratorNotFound(CollaboratorError):
    """Raised when a collaborator is not found."""


class CannotModifyOwner(CollaboratorError):
    """Raised when trying to modify the event owner's role or remove them."""


class OwnershipTransferAttempt(CollaboratorError):
    """Raised when an operation attempts to transfer event ownership.

    Ownership is determined by Event.planner_id and is NEVER a
    collaboration role.  A collaboration must NEVER transfer ownership.
    """


class EventNotActiveForInvitations(CollaboratorError):
    """Raised when trying to create an invitation for a non-active event.

    Only ACTIVE events may create new collaboration invitations.
    Do not allow invitations to deleted, cancelled, completed,
    or archived events.
    """
