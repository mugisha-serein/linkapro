"""Collaboration query handlers for the event planning application layer."""

import uuid

from application.events.collaboration.dtos import CollaboratorDTO
from application.events.collaboration.mappers import to_collaborator_dto
from domain.events.collaboration.interfaces import CollaboratorRepository


class CollaborationQueryHandlers:
    def __init__(self, collaborator_repo: CollaboratorRepository):
        self.collaborator_repo = collaborator_repo

    def list_collaborators(
        self, event_id: uuid.UUID, include_inactive: bool = False
    ) -> list[CollaboratorDTO]:
        collaborators = self.collaborator_repo.list_by_event(
            event_id, include_inactive=include_inactive
        )
        return [to_collaborator_dto(c) for c in collaborators]

    def get_collaborator(
        self, event_id: uuid.UUID, user_id: uuid.UUID
    ) -> CollaboratorDTO | None:
        collaborator = self.collaborator_repo.get_by_event_and_user(event_id, user_id)
        if not collaborator:
            return None
        return to_collaborator_dto(collaborator)
