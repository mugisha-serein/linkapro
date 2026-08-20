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
