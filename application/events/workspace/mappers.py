"""Mappers for the workspace application module."""

from application.events.workspace.dtos import (
    BudgetItemDTO,
    DocumentDTO,
    QuestionAnswerDTO,
    StageDTO,
    TaskDTO,
    TimelineItemDTO,
    VendorRequirementDTO,
)
from domain.events.workspace.entity import (
    EventBudgetItem,
    EventDocument,
    EventQuestionAnswer,
    EventStage,
    EventTask,
    EventTimelineItem,
    EventVendorRequirement,
)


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


def _money_to_str(m) -> str:
    """Convert a Money (or None) to a plain string of its Decimal amount."""
    if m is None:
        return ""
    if hasattr(m, "amount"):
        return str(m.amount)
    return str(m)


def to_budget_item_dto(b: EventBudgetItem) -> BudgetItemDTO:
    return BudgetItemDTO(
        id=b.id,
        event_id=b.event_id,
        stage_id=b.stage_id,
        category=b.category,
        item=b.item,
        status=b.status.value,
        estimated_cost=_money_to_str(b.estimated_cost),
        actual_cost=_money_to_str(b.actual_cost) if b.actual_cost is not None else None,
        notes=b.notes,
        order=b.order,
        version=b.version,
    )


def to_vendor_requirement_dto(v: EventVendorRequirement) -> VendorRequirementDTO:
    return VendorRequirementDTO(
        id=v.id,
        event_id=v.event_id,
        stage_id=v.stage_id,
        category=v.category,
        title=v.title,
        description=v.description,
        minimum_budget=_money_to_str(v.minimum_budget) if v.minimum_budget is not None else None,
        maximum_budget=_money_to_str(v.maximum_budget) if v.maximum_budget is not None else None,
        status=v.status.value,
        notes=v.notes,
        order=v.order,
        version=v.version,
    )


def to_question_answer_dto(qa: EventQuestionAnswer) -> QuestionAnswerDTO:
    return QuestionAnswerDTO(
        id=qa.id,
        event_id=qa.event_id,
        stage_id=qa.stage_id,
        question=qa.question,
        answer=qa.answer,
        version=qa.version,
    )


def to_timeline_item_dto(t: EventTimelineItem) -> TimelineItemDTO:
    return TimelineItemDTO(
        id=t.id,
        event_id=t.event_id,
        stage_id=t.stage_id,
        title=t.title,
        scheduled_at=t.scheduled_at,
        location=t.location,
        description=t.description,
        status=t.status.value,
        order=t.order,
        version=t.version,
    )


def to_document_dto(d: EventDocument) -> DocumentDTO:
    return DocumentDTO(
        id=d.id,
        event_id=d.event_id,
        stage_id=d.stage_id,
        title=d.title,
        document_type=d.document_type,
        file_url=d.file_url,
        notes=d.notes,
        version=d.version,
    )
