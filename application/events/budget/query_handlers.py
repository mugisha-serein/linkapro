import uuid

from application.events.budget.dtos import BudgetLineDTO
from application.events.budget.mappers import to_budget_dto
from application.events.shared.authorization import (
    AuthorizationError,
    require_owner_or_co_planner,
)
from domain.events.budget.interfaces import IBudgetLineRepository
from domain.events.collaboration.interfaces import CollaboratorRepository
from domain.events.event.errors import EventNotFound
from domain.events.event.interfaces import IEventRepository


class BudgetQueryHandlers:
    def __init__(
        self,
        budget_repo: IBudgetLineRepository,
        event_repo: IEventRepository | None = None,
        collaborator_repo: CollaboratorRepository | None = None,
    ):
        self.budget_repo = budget_repo
        self.event_repo = event_repo
        self.collaborator_repo = collaborator_repo

    def list_budget_lines(
        self, event_id: uuid.UUID, actor_id: uuid.UUID | None = None
    ) -> list[BudgetLineDTO]:
        if actor_id is not None and self.event_repo is not None:
            self._require_read_access(event_id, actor_id)
        # Resolve event currency for DTOs
        event = self.event_repo.get_by_id(event_id) if self.event_repo else None
        currency = event.currency if event else ""
        lines = self.budget_repo.list_by_event(event_id)
        return [to_budget_dto(line, currency=currency) for line in lines]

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
            "You do not have permission to view this event's budget."
        )
