"""Event query handlers — return application DTOs, not domain entities."""

import uuid

from application.events.event.dtos import EventDTO
from application.events.event.mappers import to_event_dto
from application.events.shared.authorization import (
    AuthorizationError,
    require_owner_or_co_planner,
)
from domain.events.collaboration.interfaces import CollaboratorRepository
from domain.events.event.errors import EventNotFound
from domain.events.event.interfaces import IEventRepository


class EventQueryHandlers:
    def __init__(
        self,
        event_repo: IEventRepository,
        collaborator_repo: CollaboratorRepository | None = None,
        vendor_assignment_repo=None,
    ):
        self.event_repo = event_repo
        self.collaborator_repo = collaborator_repo
        self.vendor_assignment_repo = vendor_assignment_repo

    def get_event(self, event_id: uuid.UUID, actor_id: uuid.UUID) -> EventDTO:
        """Load an event and verify the actor is authorized to view it.

        Owners and co_planners can view. vendor collaborators can also view.
        """
        event = self.event_repo.get_by_id(event_id)
        if event is None:
            raise EventNotFound("Event not found")
        self._authorize_read(actor_id, event)
        vendors_count = 0
        if self.vendor_assignment_repo is not None:
            counts = self.vendor_assignment_repo.count_by_events([event.id])
            vendors_count = counts.get(event.id, 0)
        return to_event_dto(event, vendors_count=vendors_count)

    def list_my_events(self, actor_id: uuid.UUID) -> list[EventDTO]:
        """List events owned by the authenticated actor.

        The planner scope is derived from actor_id — no caller-supplied
        planner_id is accepted.  This prevents cross-owner enumeration.
        """
        events = self.event_repo.list_by_planner(actor_id)
        # Batch-compute vendor counts for all events.
        vendors_counts = {}
        if self.vendor_assignment_repo is not None and events:
            event_ids = [e.id for e in events]
            vendors_counts = self.vendor_assignment_repo.count_by_events(event_ids)
        return [to_event_dto(e, vendors_count=vendors_counts.get(e.id, 0)) for e in events]

    def _authorize_read(self, actor_id: uuid.UUID, event) -> None:
        """Verify the actor can read the event (owner, co_planner, or vendor)."""
        actor_role = None
        if self.collaborator_repo is not None:
            collab = self.collaborator_repo.get_by_event_and_user(
                event.id, actor_id
            )
            if collab and collab.is_active:
                actor_role = collab.role
        # For reads, owner or any collaborator role is allowed.
        if event.planner_id == actor_id:
            return
        if actor_role is not None:
            return  # any active collaborator can read
        raise AuthorizationError(
            "You do not have permission to view this event."
        )
