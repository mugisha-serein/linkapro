"""Budget item query handlers.

List budget items for an event with OWNER-only authorization.
"""

import uuid

from application.events.workspace.dtos import BudgetItemDTO
from application.events.workspace.mappers import to_budget_item_dto
from domain.events.event.interfaces import IEventRepository
from domain.events.workspace.interfaces import BudgetItemRepository


def list_budget_items(
    budget_item_repo: BudgetItemRepository,
    event_id: uuid.UUID,
    actor_id: uuid.UUID | None = None,
    event_repo: IEventRepository | None = None,
) -> list[BudgetItemDTO]:
    """List all budget items for an event.

    Parameters
    ----------
    budget_item_repo : BudgetItemRepository
        Repository for budget item data retrieval.
    event_id : uuid.UUID
        The event to list budget items for.
    actor_id : uuid.UUID | None
        If provided, authorization is enforced (OWNER-only).
    event_repo : IEventRepository | None
        Required for authorization when actor_id is provided.
    """
    if actor_id is not None and event_repo is not None:
        from .common import require_owner_access
        require_owner_access(event_repo, event_id, actor_id)

    items = budget_item_repo.list_by_event(event_id)
    return [to_budget_item_dto(i) for i in items]
