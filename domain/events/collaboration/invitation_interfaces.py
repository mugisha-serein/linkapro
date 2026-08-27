"""Repository interfaces for the CollaboratorInvitation aggregate."""

from abc import ABC, abstractmethod
from uuid import UUID

from domain.events.collaboration.invitation import CollaboratorInvitation


class CollaboratorInvitationRepository(ABC):
    """Abstract repository for collaborator invitation persistence."""

    @abstractmethod
    def get_by_id(self, invitation_id: UUID) -> CollaboratorInvitation | None:
        """Return an invitation by ID, or None."""

    @abstractmethod
    def get_pending_by_event_and_user(
        self, event_id: UUID, invitee_id: UUID
    ) -> CollaboratorInvitation | None:
        """Return the pending invitation for a specific event and invitee, or None."""

    @abstractmethod
    def list_by_event(
        self, event_id: UUID, include_expired: bool = False
    ) -> list[CollaboratorInvitation]:
        """Return all invitations for an event."""

    @abstractmethod
    def list_pending_by_event(self, event_id: UUID) -> list[CollaboratorInvitation]:
        """Return all pending invitations for an event."""

    @abstractmethod
    def list_expired_pending(self) -> list[CollaboratorInvitation]:
        """Return all PENDING invitations whose expires_at has passed.

        Used by the background expiration task to batch-expire stale
        invitations.  The domain entity's accept/decline/revoke methods
        also check expiry server-side, but this method ensures the DB
        status is kept in sync for queries and UI display.
        """

    @abstractmethod
    def save(self, invitation: CollaboratorInvitation) -> CollaboratorInvitation:
        """Persist an invitation (create or update)."""

    @abstractmethod
    def delete(self, invitation_id: UUID) -> None:
        """Hard-delete an invitation."""
