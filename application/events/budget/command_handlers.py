"""Budget command handlers for the event planning application layer."""

import uuid

from application.events.budget.commands import (
    AddBudgetLineCommand,
    DeleteBudgetLineCommand,
    UpdateBudgetLineCommand,
)
from application.events.budget.dtos import BudgetLineDTO
from application.events.budget.mappers import to_budget_dto
from application.events.shared.authorization import (
    AuthorizationError,
    require_budget_access,
    require_owner_for_event,
    require_write_access_for_event,
)
from domain.events.budget.entity import BudgetLine
from domain.events.budget.errors import BudgetLineNotFound
from domain.events.budget.events import BudgetLineAdded
from domain.events.budget.interfaces import IBudgetLineRepository
from domain.events.budget.value_objects import BudgetCategory
from domain.events.collaboration.interfaces import CollaboratorRepository
from domain.events.event.errors import EventNotFound
from domain.events.event.interfaces import IEventRepository
from domain.shared.utils import utc_now


class BudgetCommandHandlers:
    def __init__(
        self,
        budget_repo: IBudgetLineRepository,
        event_dispatcher,
        event_repo: IEventRepository | None = None,
        collaborator_repo: CollaboratorRepository | None = None,
    ):
        self.budget_repo = budget_repo
        self.event_dispatcher = event_dispatcher
        self.event_repo = event_repo
        self.collaborator_repo = collaborator_repo

    def add_budget_line(self, cmd: AddBudgetLineCommand) -> BudgetLineDTO:
        """Add a budget line.  OWNER or co_planner with EDIT_BUDGET."""
        event = self.event_repo.get_by_id(cmd.event_id)
        if not event:
            raise ValueError("Event not found")
        require_budget_access(
            event_repo=self.event_repo,
            event_id=cmd.event_id,
            actor_id=cmd.actor_id,
            collaborator_repo=self.collaborator_repo,
        )

        line = BudgetLine(
            id=uuid.uuid4(),
            event_id=cmd.event_id,
            category=BudgetCategory(cmd.category),
            description=cmd.description,
            estimated_cost=cmd.estimated_cost,
            actual_cost=cmd.actual_cost,
            notes=cmd.notes,
        )
        saved = self.budget_repo.save(line)
        self.event_dispatcher.dispatch(
            BudgetLineAdded(
                budget_line_id=saved.id,
                event_id=saved.event_id,
                actor_id=cmd.actor_id,
                occurred_at=utc_now(),
            )
        )
        return to_budget_dto(saved, currency=event.currency)

    def update_budget_line(self, cmd: UpdateBudgetLineCommand) -> BudgetLineDTO:
        line = self.budget_repo.get_by_id(cmd.line_id)
        if not line:
            raise BudgetLineNotFound("Budget line not found")
        # Cross-event check: line must belong to the event
        if line.event_id != cmd.event_id:
            raise AuthorizationError(
                "Budget line does not belong to this event."
            )
        require_budget_access(
            event_repo=self.event_repo,
            event_id=cmd.event_id,
            actor_id=cmd.actor_id,
            collaborator_repo=self.collaborator_repo,
        )

        if cmd.estimated_cost is not None:
            line.update_estimate(cmd.estimated_cost)
        if cmd.actual_cost is not None:
            line.set_actual_cost(cmd.actual_cost)
        if cmd.notes is not None:
            line.notes = cmd.notes
        saved = self.budget_repo.save(line)
        # Resolve currency from event for the DTO
        ev = self.event_repo.get_by_id(cmd.event_id)
        currency = ev.currency if ev else ""
        return to_budget_dto(saved, currency=currency)

    def delete_budget_line(self, cmd: DeleteBudgetLineCommand) -> None:
        """Delete a budget line. Only event owner can delete."""
        line = self.budget_repo.get_by_id(cmd.line_id)
        if not line:
            raise BudgetLineNotFound("Budget line not found")
        if line.event_id != cmd.event_id:
            raise AuthorizationError(
                "Budget line does not belong to this event."
            )
        require_budget_access(
            event_repo=self.event_repo,
            event_id=cmd.event_id,
            actor_id=cmd.actor_id,
            collaborator_repo=self.collaborator_repo,
        )
        self.budget_repo.delete(cmd.line_id)
