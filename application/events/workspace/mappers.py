"""Mappers for the workspace application module."""

from application.events.workspace.dtos import BudgetItemDTO, StageDTO, TaskDTO
from domain.events.workspace.entity import EventBudgetItem, EventStage, EventTask


def to_stage_dto(s: EventStage) -> StageDTO:
    return StageDTO(
        id=s.id,
        event_id=s.event_id,
        name=s.name,
        slug=s.slug,
        description=s.description,
        status=s.status.value,
        order=s.order,
        version=s.version,
    )


def to_task_dto(t: EventTask) -> TaskDTO:
    return TaskDTO(
        id=t.id,
        event_id=t.event_id,
        stage_id=t.stage_id,
        title=t.title,
        description=t.description,
        status=t.status.value,
        assigned_to=t.assigned_to,
        due_date=t.due_date,
        order=t.order,
        version=t.version,
    )


def to_budget_item_dto(b: EventBudgetItem) -> BudgetItemDTO:
    return BudgetItemDTO(
        id=b.id,
        event_id=b.event_id,
        stage_id=b.stage_id,
        name=b.name,
        description=b.description,
        status=b.status.value,
        estimated_cost=str(b.estimated_cost),
        actual_cost=str(b.actual_cost) if b.actual_cost is not None else None,
        currency=b.currency,
        order=b.order,
        version=b.version,
    )
