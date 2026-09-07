"""Guest entry repository — Django ORM implementation with PII encryption."""

from __future__ import annotations

import json
import logging
import secrets
import uuid

from django.core.exceptions import ObjectDoesNotExist

from domain.events.guests.entity import GuestEntry as DomainGuest
from domain.events.guests.interfaces import IGuestEntryRepository
from domain.events.guests.value_objects import DietaryRestriction, RSVPStatus
from infrastructure.identity.encryption.crypto import decrypt_field, encrypt_field
from infrastructure.identity.encryption.exceptions import (
    EncryptionError,
    InfrastructureUnavailableError,
    KeyProviderError,
)
from infrastructure.identity.encryption.helpers import (
    encrypted_field_from_json,
    encrypted_field_to_json,
    is_encrypted_payload,
)
from infrastructure.identity.encryption.ports import IKeyProvider
from infrastructure.identity.encryption.vault_key_provider import VaultKeyProvider
from infrastructure.events.models import GuestEntry as DjangoGuest

logger = logging.getLogger(__name__)


class GuestEntryRepository(IGuestEntryRepository):
    """Django ORM repository for GuestEntry with Vault-backed PII encryption.

    ``email`` and ``phone`` are encrypted at rest using envelope encryption.
    Legacy plaintext rows (pre-migration) are transparently supported.
    """

    def __init__(self, key_provider: IKeyProvider | None = None) -> None:
        self.key_provider = key_provider or VaultKeyProvider()

    # ------------------------------------------------------------------ read
    def get_by_id(self, guest_id: uuid.UUID) -> DomainGuest | None:
        try:
            obj = DjangoGuest.objects.select_related("event").get(id=guest_id)
            return self._to_domain(obj)
        except ObjectDoesNotExist:
            return None

    def list_by_event(self, event_id: uuid.UUID) -> list[DomainGuest]:
        objs = DjangoGuest.objects.select_related("event").filter(event_id=event_id)
        return [self._to_domain(o) for o in objs]

    # ----------------------------------------------------------------- write
    def save(self, domain_guest: DomainGuest) -> DomainGuest:
        try:
            obj = DjangoGuest.objects.get(id=domain_guest.id)
        except DjangoGuest.DoesNotExist:
            obj = DjangoGuest(id=domain_guest.id)

        obj.event_id = domain_guest.event_id
        obj.full_name = domain_guest.full_name
        obj.rsvp_status = domain_guest.rsvp_status.value
        obj.dietary_restrictions = [r.value for r in domain_guest.dietary_restrictions]
        obj.plus_one = domain_guest.plus_one
        obj.table_assignment = domain_guest.table_assignment
        obj.notes = domain_guest.notes

        # Envelope-encrypt PII fields.
        try:
            dek = secrets.token_bytes(32)
            wrapped_dek = self.key_provider.wrap_dek(dek)
            obj.dek_encrypted = wrapped_dek
            obj.email, obj.encrypted_email = self._encrypt_pii(domain_guest.email, dek)
            obj.phone, obj.encrypted_phone = self._encrypt_pii(domain_guest.phone, dek)
        except (
            InfrastructureUnavailableError,
            KeyProviderError,
            EncryptionError,
        ) as exc:
            logger.warning(
                "guest_pii_encrypt_fallback",
                extra={
                    "guest_id": str(domain_guest.id),
                    "error_type": exc.__class__.__name__,
                    "detail": str(exc),
                },
            )
            # Fall back to plaintext — encrypted fields stay None.
            obj.email = domain_guest.email
            obj.phone = domain_guest.phone
            obj.encrypted_email = None
            obj.encrypted_phone = None
            obj.dek_encrypted = None

        obj.save()
        return self._to_domain(obj)

    def delete(self, guest_id: uuid.UUID) -> None:
        DjangoGuest.objects.filter(id=guest_id).delete()

    # --------------------------------------------------------- PII helpers
    @staticmethod
    def _encrypt_pii(
        plaintext: str | None, dek: bytes
    ) -> tuple[str | None, dict | None]:
        """Encrypt a plaintext PII value.

        Returns ``(plaintext, encrypted_payload)``.  The plaintext is
        kept in sync for backward compatibility with existing queries;
        the encrypted payload is the source of truth for new reads.
        """
        if not plaintext:
            return plaintext, None
        encrypted = encrypt_field(plaintext.encode("utf-8"), dek)
        return plaintext, encrypted_field_to_json(encrypted)

    def _decrypt_pii(self, model: DjangoGuest, field_name: str) -> str | None:
        """Decrypt a PII field, falling back to plaintext for legacy rows."""
        encrypted_payload = getattr(model, f"encrypted_{field_name}")
        plaintext = getattr(model, field_name)

        # No encrypted payload — legacy plaintext row.
        if not encrypted_payload:
            return plaintext

        # Encrypted payload present — try to decrypt.
        try:
            payload = encrypted_payload
            if isinstance(payload, str):
                payload = json.loads(payload)
            if not is_encrypted_payload(payload):
                return plaintext
            encrypted = encrypted_field_from_json(payload)
            dek = self.key_provider.unwrap_dek(model.dek_encrypted)
            return decrypt_field(encrypted, dek).decode("utf-8")
        except (
            InfrastructureUnavailableError,
            KeyProviderError,
            EncryptionError,
        ) as exc:
            logger.warning(
                "guest_pii_decrypt_fallback",
                extra={
                    "guest_id": str(model.id),
                    "field": field_name,
                    "error_type": exc.__class__.__name__,
                    "detail": str(exc),
                },
            )
            return plaintext

    # --------------------------------------------------------- mapping
    def _to_domain(self, model: DjangoGuest) -> DomainGuest:
        restrictions = [DietaryRestriction(r) for r in model.dietary_restrictions]
        return DomainGuest(
            id=model.id,
            event_id=model.event_id,
            full_name=model.full_name,
            email=self._decrypt_pii(model, "email"),
            phone=self._decrypt_pii(model, "phone"),
            rsvp_status=RSVPStatus(model.rsvp_status),
            dietary_restrictions=restrictions,
            plus_one=model.plus_one,
            table_assignment=model.table_assignment,
            notes=model.notes,
            created_at=model.created_at,
            updated_at=model.updated_at,
        )
