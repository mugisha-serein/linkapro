"""Collaborator repository — Django ORM implementation."""

import uuid

from django.core.exceptions import ObjectDoesNotExist

from domain.events.collaboration.entity import Collaborator
from domain.events.collaboration.interfaces import (
    CollaboratorRepository as ICollaboratorRepository,
)
from domain.events.collaboration.value_objects import CollaboratorRole
from interface.events.models import EventCollaborator as DjangoCollaborator


class CollaboratorRepository(ICollaboratorRepository):
    def get_by_id(self, collaborator_id: uuid.UUID) -> Collaborator | None:
        try:
            obj = DjangoCollaborator.objects.select_related(
                "event", "user", "vendor_profile"
            ).get(id=collaborator_id)
            return self._to_domain(obj)
        except ObjectDoesNotExist:
            return None

    def get_by_event_and_user(
        self, event_id: uuid.UUID, user_id: uuid.UUID
    ) -> Collaborator | None:
        try:
            obj = DjangoCollaborator.objects.select_related(
                "event", "user", "vendor_profile"
            ).get(
                event_id=event_id, user_id=user_id, is_active=True
            )
            return self._to_domain(obj)
        except ObjectDoesNotExist:
            return None

    def list_by_event(
        self, event_id: uuid.UUID, include_inactive: bool = False
    ) -> list[Collaborator]:
        qs = DjangoCollaborator.objects.select_related(
            "event", "user", "vendor_profile"
        ).filter(event_id=event_id)
        if not include_inactive:
            qs = qs.filter(is_active=True)
        return [self._to_domain(obj) for obj in qs]

    def save(self, collaborator: Collaborator) -> Collaborator:
        try:
            obj = DjangoCollaborator.objects.get(id=collaborator.id)
        except DjangoCollaborator.DoesNotExist:
            obj = DjangoCollaborator(id=collaborator.id)

        obj.event_id = collaborator.event_id
        obj.user_id = collaborator.user_id
        obj.role = collaborator.role.value
        obj.vendor_profile_id = collaborator.vendor_profile_id
        obj.invited_by_id = collaborator.invited_by_id
        obj.is_active = collaborator.is_active
        obj.removed_at = collaborator.removed_at
        obj.save()
        return self._to_domain(obj)

    def delete(self, collaborator_id: uuid.UUID) -> None:
        DjangoCollaborator.objects.filter(id=collaborator_id).delete()

    def _to_domain(self, model: DjangoCollaborator) -> Collaborator:
        return Collaborator(
            id=model.id,
            event_id=model.event_id,
            user_id=model.user_id,
            role=CollaboratorRole(model.role),
            invited_by_id=model.invited_by_id,
            vendor_profile_id=model.vendor_profile_id,
            is_active=model.is_active,
            removed_at=model.removed_at,
            created_at=model.created_at,
            updated_at=model.updated_at,
        )
