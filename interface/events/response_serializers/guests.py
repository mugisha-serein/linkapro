"""Guest response serialization."""


def serialize_guest_dto(dto):
    return {
        "id": str(dto.id),
        "event_id": str(dto.event_id),
        "full_name": dto.full_name,
        "email": dto.email,
        "phone": dto.phone,
        "rsvp_status": dto.rsvp_status,
        "dietary_restrictions": dto.dietary_restrictions,
        "plus_one": dto.plus_one,
        "table_assignment": dto.table_assignment,
        "notes": dto.notes,
        "created_at": getattr(dto, "created_at", None) and dto.created_at.isoformat(),
        "updated_at": getattr(dto, "updated_at", None) and dto.updated_at.isoformat(),
    }
