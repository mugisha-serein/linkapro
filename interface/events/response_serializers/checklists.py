"""Checklist response serialization."""


def serialize_checklist_dto(dto):
    return {
        "id": str(dto.id),
        "event_id": str(dto.event_id),
        "name": dto.name,
        "due_date": dto.due_date.isoformat()
        if getattr(dto, "due_date", None)
        else None,
        "priority": getattr(dto, "priority", "medium"),
        "assigned_to": getattr(dto, "assigned_to", None),
        "category": getattr(dto, "category", "other"),
        "status": getattr(dto, "status", "pending"),
        "completed_at": (
            dto.completed_at.isoformat() if getattr(dto, "completed_at", None) else None
        ),
        "completed_by": str(dto.completed_by) if getattr(dto, "completed_by", None) else None,
        "is_deleted": getattr(dto, "is_deleted", False),
        "created_at": getattr(dto, "created_at", None) and dto.created_at.isoformat(),
        "updated_at": getattr(dto, "updated_at", None) and dto.updated_at.isoformat(),
    }


def serialize_checklist_item_dto(dto):
    return {
        "id": str(dto.id),
        "checklist_id": str(dto.checklist_id),
        "description": dto.description,
        "status": dto.status,
        "due_date": dto.due_date.isoformat() if dto.due_date else None,
        "assigned_to": dto.assigned_to,
        "order": dto.order,
        "created_at": getattr(dto, "created_at", None) and dto.created_at.isoformat(),
        "updated_at": getattr(dto, "updated_at", None) and dto.updated_at.isoformat(),
    }
