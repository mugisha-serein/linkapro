"""Budget item command handlers.

Handles budget item status transitions.
"""

from application.events.workspace.commands import TransitionBudgetItemStatusCommand
from application.events.workspace.dtos import BudgetItemDTO
from application.events.workspace.mappers import to_budget_item_dto
from domain.events.workspace.errors import BudgetItemNotFoundError
from domain.events.workspace.events import BudgetItemStatusChanged
from domain.events.workspace.value_objects import BudgetItemStatus


def transition_budget_item_status(
    handler, cmd: TransitionBudgetItemStatusCommand
) -> BudgetItemDTO:
    """Transition budget item to a target status."""
    handler._require_owner(cmd.event_id, cmd.actor_id)

    item = handler.budget_item_repo.get_by_id(cmd.item_id)
    if not item or item.event_id != cmd.event_id:
        raise BudgetItemNotFoundError("Budget item not found.")

    handler._check_version(item, cmd.expected_version)

    old_status = item.status
    item.transition_status(BudgetItemStatus(cmd.target_status))
    saved = handler.budget_item_repo.save(item)

    handler.event_dispatcher.dispatch(
        BudgetItemStatusChanged(
            event_id=cmd.event_id,
            item_id=saved.id,
            old_status=old_status.value,
            new_status=saved.status.value,
            changed_by=cmd.actor_id,
        )
    )
    return to_budget_item_dto(saved)
