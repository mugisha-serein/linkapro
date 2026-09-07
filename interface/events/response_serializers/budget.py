"""Budget response serialization."""


def serialize_budget_line_dto(dto):
    return {
        "id": str(dto.id),
        "event_id": str(dto.event_id),
        "category": dto.category,
        "description": dto.description,
        "estimated_cost": str(dto.estimated_cost),
        "actual_cost": str(dto.actual_cost) if dto.actual_cost is not None else None,
        "currency": getattr(dto, "currency", "") or None,
        "notes": dto.notes,
        "created_at": getattr(dto, "created_at", None) and dto.created_at.isoformat(),
        "updated_at": getattr(dto, "updated_at", None) and dto.updated_at.isoformat(),
    }
