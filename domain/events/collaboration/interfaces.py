"""Repository interfaces for the collaboration aggregate."""

from abc import ABC, abstractmethod
from uuid import UUID

from domain.events.collaboration.entity import Collaborator


class CollaboratorRepository(ABC):
    """Abstract repository for collaborator persistence."""

    @abstractmethod
    def get_by_id(self, collaborator_id: UUID) -> Collaborator | None:
        """Return a collaborator by ID, or None."""

    @abstractmethod
    def get_by_event_and_user(
        self, event_id: UUID, user_id: UUID
    ) -> Collaborator | None:
        """Return an active collaborator for a specific event and user, or None."""

    @abstractmethod
    def list_by_event(
        self, event_id: UUID, include_inactive: bool = False
    ) -> list[Collaborator]:
        """Return all collaborators for an event."""

    @abstractmethod
    def save(self, collaborator: Collaborator) -> Collaborator:
        """Persist a collaborator (create or update)."""

    @abstractmethod
    def delete(self, collaborator_id: UUID) -> None:
        """Hard-delete a collaborator."""
