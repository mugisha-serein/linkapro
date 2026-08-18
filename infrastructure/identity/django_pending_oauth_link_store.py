"""Django cache-backed, encrypted store for pending OAuth auto-links."""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import secrets
from datetime import datetime

from django.conf import settings
from django.core.cache import cache

from application.identity.oauth.google_login_command import (
    GoogleLoginCommand,
    ProviderIdentity,
)
from application.identity.oauth.pending_oauth_link import PendingOAuthLink
from application.identity.shared.ports import PendingOAuthLinkStore
from domain.identity.account import AccountRole
from domain.identity.credentials import Email
from domain.identity.oauth import OAuthAccessToken, OAuthProvider, OAuthRefreshToken
from domain.shared.utils import utc_now
from infrastructure.identity.encryption.crypto import decrypt_field, encrypt_field
from infrastructure.identity.encryption.helpers import (
    encrypted_field_from_json,
    encrypted_field_to_json,
    is_encrypted_payload,
)
from infrastructure.identity.encryption.ports import IKeyProvider
from infrastructure.identity.encryption.value_objects import EncryptedField
from infrastructure.identity.encryption.vault_key_provider import VaultKeyProvider

logger = logging.getLogger(__name__)

# Crash-guard TTL for the atomic-take claim key: if a request dies between
# claiming and reading, the claim expires (leaving the payload intact and
# re-claimable) instead of blocking the grant forever.
_TAKE_CLAIM_TTL_SECONDS = 30


def _signing_key() -> bytes:
    return str(settings.SECRET_KEY).encode("utf-8")


def _cache_key(grant: str) -> str:
    digest = hmac.new(_signing_key(), grant.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"pending-oauth-link:{digest}"


def _serialize(link: PendingOAuthLink) -> dict:
    identity = link.command.identity
    return {
        "version": 1,
        "created_at": link.created_at.isoformat(),
        "expires_at": link.expires_at.isoformat(),
        "command": {
            "provider": identity.provider.value,
            "provider_user_id": identity.provider_user_id,
            "email": str(identity.email),
            "first_name": identity.first_name,
            "last_name": identity.last_name,
            "email_verified": identity.email_verified,
            "access_token": link.command.access_token.reveal_for_provider_sync(),
            "refresh_token": (
                link.command.refresh_token.reveal_for_provider_sync()
                if link.command.refresh_token
                else None
            ),
            "expires_at": link.command.expires_at.isoformat(),
            "signup_role": link.command.signup_role.value
            if link.command.signup_role
            else None,
        },
    }


def _deserialize(grant: str, data: dict) -> PendingOAuthLink | None:
    try:
        command_data = data["command"]
        expires_at = datetime.fromisoformat(str(data["expires_at"]))
        command = GoogleLoginCommand(
            identity=ProviderIdentity(
                provider=OAuthProvider(str(command_data["provider"])),
                provider_user_id=str(command_data["provider_user_id"]),
                email=Email(str(command_data["email"])),
                first_name=str(command_data.get("first_name") or ""),
                last_name=str(command_data.get("last_name") or ""),
                email_verified=command_data.get("email_verified"),
            ),
            access_token=OAuthAccessToken(str(command_data["access_token"])),
            refresh_token=(
                OAuthRefreshToken(str(command_data["refresh_token"]))
                if command_data.get("refresh_token")
                else None
            ),
            expires_at=datetime.fromisoformat(str(command_data["expires_at"])),
            signup_role=(
                AccountRole(str(command_data["signup_role"]))
                if command_data.get("signup_role")
                else None
            ),
        )
    except (KeyError, TypeError, ValueError):
        return None
    return PendingOAuthLink(
        grant=grant,
        command=command,
        created_at=datetime.fromisoformat(str(data["created_at"])),
        expires_at=expires_at,
    )


class DjangoPendingOAuthLinkStore(PendingOAuthLinkStore):
    def __init__(self, key_provider: IKeyProvider | None = None) -> None:
        self.key_provider = key_provider or VaultKeyProvider()

    def save(self, link: PendingOAuthLink) -> None:
        dek = secrets.token_bytes(32)
        wrapped_dek = self.key_provider.wrap_dek(dek)
        encrypted = encrypt_field(
            json.dumps(_serialize(link), separators=(",", ":")).encode("utf-8"),
            dek,
        )
        encrypted_with_dek = EncryptedField(
            ciphertext=encrypted.ciphertext,
            iv=encrypted.iv,
            tag=encrypted.tag,
            dek_encrypted=wrapped_dek,
        )
        cache.set(
            _cache_key(link.grant),
            json.dumps(encrypted_field_to_json(encrypted_with_dek)),
            timeout=link.remaining_ttl_seconds(now=utc_now()),
        )

    def get(self, grant: str) -> PendingOAuthLink | None:
        return self._read(_cache_key(grant), grant)

    def take(self, grant: str) -> PendingOAuthLink | None:
        cache_key = _cache_key(grant)
        # Claim the grant atomically: cache.add succeeds for exactly one
        # concurrent caller, so a double-submit can never both win the link.
        # The claim lives on a short TTL as a crash guard; the payload itself
        # is deleted immediately after the read.
        claim_key = f"{cache_key}:claim"
        if not cache.add(claim_key, "1", timeout=_TAKE_CLAIM_TTL_SECONDS):
            return None
        try:
            link = self._read(cache_key, grant)
            cache.delete(cache_key)
            return link
        finally:
            cache.delete(claim_key)

    def consume(self, grant: str) -> None:
        cache.delete(_cache_key(grant))

    def _read(self, cache_key: str, grant: str) -> PendingOAuthLink | None:
        raw_value = cache.get(cache_key)
        if not raw_value:
            return None
        try:
            payload = json.loads(raw_value)
        except (TypeError, ValueError):
            return None
        if not is_encrypted_payload(payload):
            return None
        try:
            encrypted = encrypted_field_from_json(payload)
            dek = self.key_provider.unwrap_dek(encrypted.dek_encrypted)
            plaintext = decrypt_field(encrypted, dek).decode("utf-8")
        except Exception as exc:
            # Fail closed: a corrupted/tampered payload or Vault outage must
            # not surface as a 500; the user simply redoes the Google flow.
            logger.exception(
                "pending_oauth_link_decrypt_failed",
                extra={"error_type": exc.__class__.__name__},
            )
            return None
        try:
            return _deserialize(grant, json.loads(plaintext))
        except (TypeError, ValueError):
            return None


__all__ = ["DjangoPendingOAuthLinkStore"]
