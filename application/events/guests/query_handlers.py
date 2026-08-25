import uuid

from application.events.guests.dtos import GuestEntryDTO
from application.events.guests.mappers import to_guest_dto
from application.events.shared.authorization import (
    AuthorizationError,
    require_owner_or_co_planner,
)
from domain.events.collaboration.interfaces import CollaboratorRepository
from domain.events.event.errors import EventNotFound
from domain.events.event.interfaces import IEventRepository
from domain.events.guests.interfaces import IGuestEntryRepository


class GuestQueryHandlers:
    def __init__(
        self,
        guest_repo: IGuestEntryRepository,
        event_repo: IEventRepository | None = None,
        collaborator_repo: CollaboratorRepository | None = None,
    ):
        self.guest_repo = guest_repo
        self.event_repo = event_repo
        self.collaborator_repo = collaborator_repo

    def list_guests(
        self, event_id: uuid.UUID, actor_id: uuid.UUID | None = None
    ) -> list[GuestEntryDTO]:
        if actor_id is not None and self.event_repo is not None:
            self._require_read_access(event_id, actor_id)
        guests = self.guest_repo.list_by_event(event_id)
        return [to_guest_dto(guest) for guest in guests]

    def _require_read_access(self, event_id: uuid.UUID, actor_id: uuid.UUID) -> None:
        event = self.event_repo.get_by_id(event_id)
        if not event:
            raise EventNotFound("Event not found")
        if event.planner_id == actor_id:
            return
        if self.collaborator_repo is not None:
            collab = self.collaborator_repo.get_by_event_and_user(event_id, actor_id)
            if collab and collab.is_active:
                return
        raise AuthorizationError(
            "You do not have permission to view this event's guests."
        )
