from application.events.checklists.dtos import ChecklistDTO, ChecklistItemDTO
from domain.events.checklists.entity import Checklist
from domain.events.checklists.item import ChecklistItem


def to_checklist_dto(c: Checklist) -> ChecklistDTO:
    return ChecklistDTO(
        id=c.id,
        event_id=c.event_id,
        name=c.name,
        due_date=c.due_date,
        priority=c.priority.value,
        assigned_to=c.assigned_to,
        category=c.category.value,
        status=c.status.value,
        completed_at=c.completed_at,
        completed_by=str(c.completed_by) if c.completed_by else None,
        is_deleted=c.is_deleted,
        created_at=c.created_at,
        updated_at=c.updated_at,
    )


def to_checklist_item_dto(i: ChecklistItem) -> ChecklistItemDTO:
    return ChecklistItemDTO(
        id=i.id,
        checklist_id=i.checklist_id,
        description=i.description,
        status=i.status.value,
        due_date=i.due_date,
        assigned_to=i.assigned_to,
        order=i.order,
    )
