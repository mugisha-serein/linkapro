"""CollaboratorInvitation repository — Django ORM implementation.

Token hashing:
  The repository hashes tokens before persistence and marks entities
  as ``_token_is_hashed=True`` when loading from the DB.  This ensures
  plaintext tokens are never stored and the domain entity can detect
  whether it needs to hash provided tokens during validation.

  The pepper (secret string for hashing) is loaded from Django settings
  and injected into the domain entity via ``_hash_pepper``.  The domain
  layer must never import Django settings directly.

Query optimization:
  All read queries use select_related to prevent N+1 queries when the
  domain entity needs event/inviter/invitee/vendor_profile context.

Repository responsibilities:
  - Persist invitation state
  - Hydrate enums/value objects correctly (CollaboratorRole, InvitationStatus)
  - Enforce required database constraints (unique pending invitation per event+invitee)
  - Support efficient event-scoped queries
  - Handle token hashing (security credential persistence)
  - Do NOT decide business authorization
"""

import uuid

from django.conf import settings as django_settings
from django.core.exceptions import ObjectDoesNotExist
from django.db import IntegrityError

from domain.events.collaboration.invitation import (
    CollaboratorInvitation,
    DuplicateInvitationPending,
    hash_token,
)
from domain.events.collaboration.invitation_interfaces import (
    CollaboratorInvitationRepository as ICollaboratorInvitationRepository,
)
from domain.events.collaboration.value_objects import (
    CollaboratorRole,
    InvitationStatus,
)
from infrastructure.events.models import CollaboratorInvitation as DjangoInvitation


def _get_hash_pepper() -> str:
    """Load the invitation token hashing pepper from Django settings.

    The pepper is a secret string used as HMAC-like input to SHA-256.
    It MUST be configured in production via COLLABORATION_INVITATION_HASH_KEY.

    RaisesImproperlyConfigured if the pepper is empty in production.
    """
    pepper = getattr(django_settings, "COLLABORATION_INVITATION_HASH_KEY", "")
    if not pepper:
        # In test environments, allow a deterministic fallback.
        # Production must always have this configured.
        from django.core.exceptions import ImproperlyConfigured
        environment = getattr(django_settings, "ENVIRONMENT", "development")
        if environment == "production":
            raise ImproperlyConfigured(
                "COLLABORATION_INVITATION_HASH_KEY must be set in production."
            )
        pepper = "linkapro-collab-invitation-dev-pepper"
    return str(pepper)

# Map old DB values to current domain values for backward compatibility.
_ROLE_MAP = {
    "vendor_read": CollaboratorRole.VENDOR,
}

# Map legacy status values to current domain enum.
_STATUS_MAP = {
    "cancelled": InvitationStatus.REVOKED,
}


class CollaboratorInvitationRepository(ICollaboratorInvitationRepository):
    def get_by_id(self, invitation_id: uuid.UUID) -> CollaboratorInvitation | None:
        try:
            obj = DjangoInvitation.objects.select_related(
                "event", "inviter", "invitee", "vendor_profile"
            ).get(id=invitation_id)
            return self._to_domain(obj)
        except ObjectDoesNotExist:
            return None

    def get_pending_by_event_and_user(
        self, event_id: uuid.UUID, invitee_id: uuid.UUID
    ) -> CollaboratorInvitation | None:
        """Return the pending invitation for a specific event and invitee.

        Filters on status=PENDING — only pending invitations are returned.
        Uses select_related to prevent N+1 on domain hydration.
        """
        try:
            obj = DjangoInvitation.objects.select_related(
                "event", "inviter", "invitee", "vendor_profile"
            ).get(
                event_id=event_id,
                invitee_id=invitee_id,
                status=DjangoInvitation.Status.PENDING,
            )
            return self._to_domain(obj)
        except ObjectDoesNotExist:
            return None

    def list_by_event(
        self, event_id: uuid.UUID, include_expired: bool = False
    ) -> list[CollaboratorInvitation]:
        """Return all invitations for an event.

        By default, excludes terminal states (expired, cancelled, revoked).
        Use include_expired=True to include all invitations.
        Uses select_related to prevent N+1 on domain hydration.
        """
        qs = DjangoInvitation.objects.select_related(
            "event", "inviter", "invitee", "vendor_profile"
        ).filter(event_id=event_id)
        if not include_expired:
            qs = qs.exclude(status__in=["expired", "cancelled", "revoked"])
        return [self._to_domain(obj) for obj in qs]

    def list_pending_by_event(self, event_id: uuid.UUID) -> list[CollaboratorInvitation]:
        """Return all pending invitations for an event."""
        qs = DjangoInvitation.objects.select_related(
            "event", "inviter", "invitee", "vendor_profile"
        ).filter(event_id=event_id, status=DjangoInvitation.Status.PENDING)
        return [self._to_domain(obj) for obj in qs]

    def list_expired_pending(self) -> list[CollaboratorInvitation]:
        """Return all PENDING invitations whose expires_at has passed.

        Used by the background expiration task to batch-expire stale
        invitations.  The domain entity's accept/decline/revoke methods
        also check expiry server-side, but this method ensures the DB
        status is kept in sync for queries and UI display.
        """
        from django.utils import timezone as django_timezone

        qs = DjangoInvitation.objects.select_related(
            "event", "inviter", "invitee", "vendor_profile"
        ).filter(
            status=DjangoInvitation.Status.PENDING,
            expires_at__isnull=False,
            expires_at__lte=django_timezone.now(),
        )
        return [self._to_domain(obj) for obj in qs]

    def save(self, invitation: CollaboratorInvitation) -> CollaboratorInvitation:
        """Persist invitation, hashing the token before storage.

        If the token is plaintext (not yet hashed), we hash it.
        If the token is empty (invalidated on accept/decline/revoke/expire),
        we store it as-is.

        Handles race conditions: if two concurrent requests try to create
        pending invitations for the same event+invitee, the DB unique
        constraint raises IntegrityError, which we convert to a domain
        exception.
        """
        try:
            obj = DjangoInvitation.objects.get(id=invitation.id)
        except DjangoInvitation.DoesNotExist:
            obj = DjangoInvitation(id=invitation.id)

        obj.event_id = invitation.event_id
        obj.inviter_id = invitation.inviter_id
        obj.invitee_id = invitation.invitee_id
        obj.role = invitation.role.value
        obj.vendor_profile_id = invitation.vendor_profile_id
        obj.status = invitation.status.value
        # Hash the token before storage if it's plaintext.
        # Empty string (invalidated) is stored as-is.
        pepper = _get_hash_pepper()
        if invitation.token and not invitation._token_is_hashed:
            obj.token = hash_token(invitation.token, pepper)
        else:
            obj.token = invitation.token
        obj.expires_at = invitation.expires_at
        obj.accepted_at = invitation.accepted_at
        obj.declined_at = invitation.declined_at
        obj.revoked_at = invitation.revoked_at
        try:
            obj.save()
        except IntegrityError:
            # The unique constraint (event, invitee, status=pending) was
            # violated — another request already created a pending invitation.
            raise DuplicateInvitationPending(
                f"A pending invitation already exists for user {invitation.invitee_id} "
                f"on event {invitation.event_id}."
            )
        return self._to_domain(obj)

    def delete(self, invitation_id: uuid.UUID) -> None:
        DjangoInvitation.objects.filter(id=invitation_id).delete()

    def _to_domain(self, model: DjangoInvitation) -> CollaboratorInvitation:
        """Map Django model to domain entity.

        Hydrates:
          - CollaboratorRole enum (with legacy "vendor_read" mapping)
          - InvitationStatus enum (with legacy "cancelled" → REVOKED mapping)
          - Sets _token_is_hashed=True so entity knows token is SHA-256 hash
        """
        # Map legacy role values.
        role = _ROLE_MAP[model.role] if model.role in _ROLE_MAP else CollaboratorRole(model.role)
        # Map legacy status values (e.g. "cancelled" → REVOKED).
        status = _STATUS_MAP[model.status] if model.status in _STATUS_MAP else InvitationStatus(model.status)
        entity = CollaboratorInvitation(
            id=model.id,
            event_id=model.event_id,
            inviter_id=model.inviter_id,
            invitee_id=model.invitee_id,
            role=role,
            vendor_profile_id=model.vendor_profile_id,
            status=status,
            token=model.token,
            expires_at=model.expires_at,
            accepted_at=model.accepted_at,
            declined_at=model.declined_at,
            revoked_at=model.revoked_at,
            created_at=model.created_at,
            updated_at=model.updated_at,
        )
        # Mark that the token field contains a hash, not plaintext,
        # and inject the pepper so validate_token() can hash provided tokens.
        object.__setattr__(entity, "_token_is_hashed", True)
        object.__setattr__(entity, "_hash_pepper", _get_hash_pepper())
        return entity
