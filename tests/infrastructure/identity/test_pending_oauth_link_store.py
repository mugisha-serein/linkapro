from datetime import timedelta

import pytest
from django.core.cache import cache

from application.identity.oauth import GoogleLoginCommand, ProviderIdentity
from application.identity.oauth.pending_oauth_link import PendingOAuthLink
from domain.identity.account import AccountRole
from domain.identity.credentials import Email
from domain.identity.oauth import OAuthAccessToken, OAuthProvider, OAuthRefreshToken
from domain.shared.utils import utc_now
from infrastructure.identity.django_pending_oauth_link_store import (
    DjangoPendingOAuthLinkStore,
)


class _KeyProvider:
    """Stateless stand-in for the Vault-backed envelope key provider."""

    _PREFIX = b"wrapped:"

    def wrap_dek(self, dek):
        return self._PREFIX + dek

    def unwrap_dek(self, wrapped):
        return wrapped[len(self._PREFIX) :]


@pytest.mark.django_db
class TestDjangoPendingOAuthLinkStore:
    @pytest.fixture(autouse=True)
    def setup(self):
        cache.clear()
        self.store = DjangoPendingOAuthLinkStore(key_provider=_KeyProvider())

    def _link(self, grant="grant-abc"):
        now = utc_now()
        command = GoogleLoginCommand(
            identity=ProviderIdentity(
                provider=OAuthProvider.GOOGLE,
                provider_user_id="google-123",
                email=Email("oauth@example.com"),
                first_name="OAuth",
                last_name="User",
                email_verified=True,
            ),
            access_token=OAuthAccessToken("google_access"),
            refresh_token=OAuthRefreshToken("google_refresh"),
            expires_at=now + timedelta(seconds=3600),
            signup_role=AccountRole.PLANNER,
        )
        return PendingOAuthLink(
            grant=grant,
            command=command,
            created_at=now,
            expires_at=now + timedelta(minutes=5),
        )

    def test_save_get_roundtrip_preserves_command(self):
        link = self._link()
        self.store.save(link)

        restored = self.store.get(link.grant)

        assert restored is not None
        assert restored.grant == link.grant
        assert restored.created_at == link.created_at
        assert restored.expires_at == link.expires_at
        assert restored.command.identity.provider_user_id == "google-123"
        assert restored.command.identity.email.value == "oauth@example.com"
        assert restored.command.identity.email_verified is True
        assert (
            restored.command.access_token.reveal_for_provider_sync() == "google_access"
        )
        assert (
            restored.command.refresh_token.reveal_for_provider_sync()
            == "google_refresh"
        )
        assert restored.command.expires_at == link.command.expires_at
        assert restored.command.signup_role is AccountRole.PLANNER

    def test_unknown_grant_returns_none(self):
        assert self.store.get("never-saved") is None

    def test_consume_removes_link(self):
        link = self._link()
        self.store.save(link)
        self.store.consume(link.grant)

        assert self.store.get(link.grant) is None

    def test_take_returns_link_exactly_once(self):
        link = self._link()
        self.store.save(link)

        first = self.store.take(link.grant)
        second = self.store.take(link.grant)

        assert first is not None
        assert first.grant == link.grant
        assert first.command.identity.provider_user_id == "google-123"
        assert second is None
        assert self.store.get(link.grant) is None

    def test_take_unknown_grant_returns_none(self):
        assert self.store.take("never-saved") is None

    def test_stored_payload_is_encrypted_at_rest(self):
        link = self._link()
        self.store.save(link)

        internal_cache = getattr(cache, "_cache", None)
        if internal_cache is None:
            pytest.skip("cache backend does not expose its store for inspection")
        serialized = "\n".join(str(value) for value in internal_cache.values())
        assert "google_access" not in serialized
        assert "google_refresh" not in serialized
        assert "oauth@example.com" not in serialized
