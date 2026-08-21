"""Repository interfaces for the guest invitation aggregate."""

from abc import ABC, abstractmethod
from uuid import UUID

from domain.events.invitation.entity import GuestInvitation


class InvitationRepository(ABC):
    """Abstract repository for invitation persistence."""

    @abstractmethod
    def get_by_id(self, invitation_id: UUID) -> GuestInvitation | None:
        """Return an invitation by ID, or None."""

    @abstractmethod
    def get_by_guest(self, guest_id: UUID) -> GuestInvitation | None:
        """Return the invitation for a specific guest, or None."""

    @abstractmethod
    def get_by_token(self, rsvp_token: str) -> GuestInvitation | None:
        """Return an invitation by its RSVP token, or None."""

    @abstractmethod
    def list_by_event(self, event_id: UUID) -> list[GuestInvitation]:
        """Return all invitations for an event."""

    @abstractmethod
    def save(self, invitation: GuestInvitation) -> GuestInvitation:
        """Persist an invitation (create or update)."""
