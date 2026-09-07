"""Timeline response serialization."""


def serialize_timeline_block_dto(dto):
    return {
        "id": str(dto.id),
        "event_id": str(dto.event_id),
        "title": dto.title,
        "start_time": dto.start_time.isoformat(),
        "end_time": dto.end_time.isoformat(),
        "description": dto.description,
        "location": dto.location,
        "order": dto.order,
        "created_at": getattr(dto, "created_at", None) and dto.created_at.isoformat(),
        "updated_at": getattr(dto, "updated_at", None) and dto.updated_at.isoformat(),
    }
