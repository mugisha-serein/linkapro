import uuid
from datetime import timedelta

import pytest

from domain.identity.oauth import (
    OAuthAccessToken,
    OAuthProvider,
    OAuthRefreshToken,
    OAuthToken,
)
from domain.shared.utils import utc_now
from infrastructure.identity.django_oauth_token_repository import (
    DjangoOAuthTokenRepository,
)
from interface.identity.models import User as DjangoUser


class _KeyProvider:
    """Stateless stand-in for the Vault-backed envelope key provider."""

    _PREFIX = b"wrapped:"

    def wrap_dek(self, dek):
        return self._PREFIX + dek

    def unwrap_dek(self, wrapped):
        return wrapped[len(self._PREFIX) :]


@pytest.mark.django_db
class TestDjangoOAuthTokenRepository:
    @pytest.fixture(autouse=True)
    def setup(self):
        self.repo = DjangoOAuthTokenRepository(key_provider=_KeyProvider())
        self.user = DjangoUser.objects.create(
            email="repo-oauth@example.com",
            first_name="Repo",
            last_name="OAuth",
            role="planner",
        )
        self.owner_id = self.user.id

    def _token(self, *, linked_at):
        now = utc_now()
        return OAuthToken(
            id=uuid.uuid4(),
            user_id=self.owner_id,
            provider=OAuthProvider.GOOGLE,
            provider_user_id="google-repo-1",
            access_token=OAuthAccessToken("google_access"),
            refresh_token=OAuthRefreshToken("google_refresh"),
            expires_at=now + timedelta(hours=1),
            created_at=now,
            linked_at=linked_at,
        )

    def test_save_and_load_round_trip_preserves_linked_at(self):
        linked_at = utc_now() - timedelta(days=2)
        token = self._token(linked_at=linked_at)
        self.repo.save(token)

        restored = self.repo.get_by_provider_and_user(
            OAuthProvider.GOOGLE, "google-repo-1"
        )

        assert restored is not None
        assert restored.user_id == self.owner_id
        assert restored.linked_at == linked_at
        assert restored.created_at == token.created_at
        assert restored.access_token.reveal_for_provider_sync() == "google_access"
        assert restored.refresh_token.reveal_for_provider_sync() == "google_refresh"

    def test_legacy_row_without_linked_at_loads_as_none(self):
        token = self._token(linked_at=None)
        self.repo.save(token)

        restored = self.repo.get_by_provider_and_user(
            OAuthProvider.GOOGLE, "google-repo-1"
        )

        assert restored is not None
        assert restored.linked_at is None
