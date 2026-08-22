"""Mappers for the collaboration application module."""

from application.events.collaboration.dtos import CollaboratorDTO
from domain.events.collaboration.entity import Collaborator


def to_collaborator_dto(c: Collaborator) -> CollaboratorDTO:
    return CollaboratorDTO(
        id=c.id,
        event_id=c.event_id,
        user_id=c.user_id,
        role=c.role.value,
        invited_by_id=c.invited_by_id,
        vendor_profile_id=c.vendor_profile_id,
        is_active=c.is_active,
        created_at=c.created_at,
        updated_at=c.updated_at,
    )
