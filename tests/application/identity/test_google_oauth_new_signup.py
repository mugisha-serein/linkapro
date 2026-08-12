import uuid
from datetime import timedelta

import pytest
from django.utils import timezone

from application.identity.errors import EmailVerificationRequiredError
from application.identity.oauth import (
    GoogleLoginCommand,
    GoogleLoginUseCase,
    ProviderIdentity,
)
from application.identity.shared.ports import NullIdentityUnitOfWork
from domain.identity.account import AccountRole
from domain.identity.credentials import Email
from domain.identity.oauth import OAuthAccessToken, OAuthProvider, OAuthRefreshToken
from infrastructure.identity.django_identity_session_store import (
    DjangoIdentitySessionStore,
)
from infrastructure.identity.django_oauth_token_repository import (
    DjangoOAuthTokenRepository,
)
from infrastructure.identity.django_user_repository import DjangoUserRepository
from infrastructure.identity.jwt_token_service import JWTTokenService
from interface.identity.models import OAuthToken as DjangoOAuthToken
from interface.identity.models import User as DjangoUser

pytestmark = pytest.mark.django_db(transaction=True)


class _Dispatcher:
    def __init__(self):
        self.events = []

    def dispatch(self, event):
        self.events.append(event)


class _Clock:
    def now(self):
        return timezone.now()


class _IdGenerator:
    def __init__(self):
        self._next = 1

    def new_id(self):
        value = uuid.UUID(int=self._next)
        self._next += 1
        return value


class _KeyProvider:
    """Stateless stand-in for the Vault-backed envelope key provider."""

    _PREFIX = b"wrapped:"

    def wrap_dek(self, dek):
        return self._PREFIX + dek

    def unwrap_dek(self, wrapped):
        return wrapped[len(self._PREFIX) :]


def test_new_google_email_creates_user_and_returns_session_tokens():
    dispatcher = _Dispatcher()
    key_provider = _KeyProvider()
    use_case = GoogleLoginUseCase(
        user_repo=DjangoUserRepository(),
        oauth_repo=DjangoOAuthTokenRepository(key_provider=key_provider),
        token_service=JWTTokenService(),
        session_store=DjangoIdentitySessionStore(),
        clock=_Clock(),
        id_generator=_IdGenerator(),
        unit_of_work=NullIdentityUnitOfWork(),
        event_dispatcher=dispatcher,
    )

    result = use_case.execute(
        GoogleLoginCommand(
            identity=ProviderIdentity(
                provider=OAuthProvider.GOOGLE,
                provider_user_id="google-new-123",
                email=Email("google-new@example.com"),
                first_name="Google",
                last_name="New",
                email_verified=True,
            ),
            access_token=OAuthAccessToken("google-access-token"),
            refresh_token=OAuthRefreshToken("google-refresh-token"),
            expires_at=timezone.now() + timedelta(seconds=3600),
            signup_role=AccountRole.PLANNER,
        )
    )

    created_user = DjangoUser.objects.get(email="google-new@example.com")
    saved_oauth_token = DjangoOAuthToken.objects.get(
        user=created_user, provider="google"
    )

    assert result.requires_2fa is False
    assert result.access
    assert result.refresh
    assert result.bootstrap_user["email"] == "google-new@example.com"
    assert created_user.role == "planner"
    assert created_user.is_verified is True
    # Tokens are stored encrypted, never as raw plaintext.
    assert saved_oauth_token.encrypted_access_token != "google-access-token"
    assert "google-access-token" not in saved_oauth_token.encrypted_access_token
    assert "google-refresh-token" not in saved_oauth_token.encrypted_refresh_token
    assert saved_oauth_token.dek_encrypted is not None

    # A fresh repository with the same key provider decrypts the stored tokens.
    token_repo = DjangoOAuthTokenRepository(key_provider=key_provider)
    decrypted = token_repo.get_by_provider_and_user(
        OAuthProvider.GOOGLE, "google-new-123"
    )
    assert decrypted is not None
    assert decrypted.access_token.reveal_for_provider_sync() == "google-access-token"
    assert decrypted.refresh_token.reveal_for_provider_sync() == "google-refresh-token"


def test_unverified_google_email_creates_pending_account_and_denies_login():
    """Vuln #1 regression: an unverified Google email claim must never create a
    fully verified account — the account is persisted pending verification and
    the login is denied through the standard EMAIL_VERIFICATION_REQUIRED path."""
    dispatcher = _Dispatcher()
    key_provider = _KeyProvider()
    use_case = GoogleLoginUseCase(
        user_repo=DjangoUserRepository(),
        oauth_repo=DjangoOAuthTokenRepository(key_provider=key_provider),
        token_service=JWTTokenService(),
        session_store=DjangoIdentitySessionStore(),
        clock=_Clock(),
        id_generator=_IdGenerator(),
        unit_of_work=NullIdentityUnitOfWork(),
        event_dispatcher=dispatcher,
    )

    with pytest.raises(EmailVerificationRequiredError):
        use_case.execute(
            GoogleLoginCommand(
                identity=ProviderIdentity(
                    provider=OAuthProvider.GOOGLE,
                    provider_user_id="google-unverified-123",
                    email=Email("google-unverified@example.com"),
                    first_name="Google",
                    last_name="Unverified",
                    email_verified=False,
                ),
                access_token=OAuthAccessToken("google-access-token"),
                refresh_token=None,
                expires_at=timezone.now() + timedelta(seconds=3600),
                signup_role=AccountRole.PLANNER,
            )
        )

    created_user = DjangoUser.objects.get(email="google-unverified@example.com")
    assert created_user.is_verified is False
    assert created_user.status == "pending_verification"
    # No session/token pair may have been issued for the pending account.
    assert not DjangoUser.objects.get(
        email="google-unverified@example.com"
    ).identity_sessions.exists()
    # Registration + OAuth link events fire for the fresh signup (previously
    # they were dropped on the deferred-login raise).
    assert [type(event).__name__ for event in dispatcher.events] == [
        "UserRegistered",
        "UserOAuthLinked",
    ]


def test_untrusted_email_cannot_auto_link_existing_passwordless_account():
    """Vuln #1 sibling regression (DB level): a Google identity claiming an
    existing verified password-less account's email without an email-verified
    claim must NOT be auto-linked — the link is not persisted and no session
    is issued (account takeover)."""
    DjangoUser.objects.create(
        id=uuid.uuid4(),
        email="social-victim@example.com",
        first_name="Social",
        last_name="Victim",
        role="planner",
        is_verified=True,
        status="active",
    )

    dispatcher = _Dispatcher()
    key_provider = _KeyProvider()
    use_case = GoogleLoginUseCase(
        user_repo=DjangoUserRepository(),
        oauth_repo=DjangoOAuthTokenRepository(key_provider=key_provider),
        token_service=JWTTokenService(),
        session_store=DjangoIdentitySessionStore(),
        clock=_Clock(),
        id_generator=_IdGenerator(),
        unit_of_work=NullIdentityUnitOfWork(),
        event_dispatcher=dispatcher,
    )

    with pytest.raises(EmailVerificationRequiredError):
        use_case.execute(
            GoogleLoginCommand(
                identity=ProviderIdentity(
                    provider=OAuthProvider.GOOGLE,
                    provider_user_id="google-attacker-456",
                    email=Email("social-victim@example.com"),
                    first_name="Google",
                    last_name="Attacker",
                    email_verified=False,
                ),
                access_token=OAuthAccessToken("google-access-token"),
                refresh_token=None,
                expires_at=timezone.now() + timedelta(seconds=3600),
                signup_role=AccountRole.PLANNER,
            )
        )

    # The attacker's identity must not be persisted as a link, and no session
    # may exist for the victim account.
    assert not DjangoOAuthToken.objects.filter(
        provider_user_id="google-attacker-456"
    ).exists()
    assert not DjangoUser.objects.get(
        email="social-victim@example.com"
    ).identity_sessions.exists()
