"""Collaborator repository — Django ORM implementation.

Race condition handling:
  The ``save()`` method catches ``IntegrityError`` from the database's
  unique constraint on (event, user, is_active=True) and converts it
  to a ``CollaboratorAlreadyExists`` domain exception.  This handles
  the case where two concurrent requests both pass the application
  check but the DB constraint catches the duplicate.

Query optimization:
  All read queries use select_related to prevent N+1 queries when the
  domain entity needs event/user/vendor_profile context.

Repository responsibilities:
  - Persist collaboration state
  - Hydrate enums/value objects correctly (CollaboratorRole)
  - Enforce required database constraints (unique event+user+active)
  - Support efficient event-scoped queries
  - Do NOT decide business authorization
"""

import uuid

from django.core.exceptions import ObjectDoesNotExist
from django.db import IntegrityError

from domain.events.collaboration.entity import Collaborator
from domain.events.collaboration.errors import CollaboratorAlreadyExists
from domain.events.collaboration.interfaces import (
    CollaboratorRepository as ICollaboratorRepository,
)
from domain.events.collaboration.value_objects import CollaboratorRole
from infrastructure.events.models import EventCollaborator as DjangoCollaborator

# Map old DB values to current domain values for backward compatibility.
_ROLE_MAP = {
    "vendor_read": CollaboratorRole.VENDOR,
}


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
        """Return the active collaborator for a specific event and user.

        Filters on is_active=True — removed collaborators are not returned.
        Uses select_related to prevent N+1 on domain hydration.
        """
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
        """Return all collaborators for an event.

        By default, only active collaborators are returned.
        Use include_inactive=True to include removed collaborators.
        Uses select_related to prevent N+1 on domain hydration.
        """
        qs = DjangoCollaborator.objects.select_related(
            "event", "user", "vendor_profile"
        ).filter(event_id=event_id)
        if not include_inactive:
            qs = qs.filter(is_active=True)
        return [self._to_domain(obj) for obj in qs]

    def save(self, collaborator: Collaborator) -> Collaborator:
        """Persist a collaborator, handling race conditions gracefully.

        If two concurrent requests both try to create an active
        collaboration for the same user/event, the DB unique constraint
        (event, user, is_active=True) will raise IntegrityError on the
        second insert.  We catch this and raise a domain exception
        instead of letting it propagate as a 500 error.
        """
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
        obj.activated_at = collaborator.activated_at
        try:
            obj.save()
        except IntegrityError:
            # The unique constraint (event, user, is_active=True) was
            # violated — another request already created this collaboration.
            raise CollaboratorAlreadyExists(
                f"A collaboration already exists for user {collaborator.user_id} "
                f"on event {collaborator.event_id}."
            )
        return self._to_domain(obj)

    def delete(self, collaborator_id: uuid.UUID) -> None:
        DjangoCollaborator.objects.filter(id=collaborator_id).delete()

    def _to_domain(self, model: DjangoCollaborator) -> Collaborator:
        """Map Django model to domain entity.

        Hydrates:
          - CollaboratorRole enum (with legacy "vendor_read" mapping)
          - All timestamps and status fields
        """
        return Collaborator(
            id=model.id,
            event_id=model.event_id,
            user_id=model.user_id,
            role=_ROLE_MAP[model.role] if model.role in _ROLE_MAP else CollaboratorRole(model.role),
            invited_by_id=model.invited_by_id,
            vendor_profile_id=model.vendor_profile_id,
            is_active=model.is_active,
            removed_at=model.removed_at,
            activated_at=model.activated_at,
            created_at=model.created_at,
            updated_at=model.updated_at,
        )
