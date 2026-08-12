import uuid
from datetime import timedelta
from unittest.mock import Mock

import pytest

from application.identity.errors import (
    InvalidCredentialsError,
    OAuthLinkGrantInvalidError,
)
from application.identity.oauth import (
    ConfirmOAuthLinkCommand,
    ConfirmOAuthLinkUseCase,
    GoogleLoginCommand,
    GoogleLoginResult,
    ProviderIdentity,
)
from application.identity.oauth.pending_oauth_link import PendingOAuthLink
from domain.identity.account import AccountRole, User, UserRole
from domain.identity.credentials import Email, PasswordHash, PlainPassword
from domain.identity.oauth import OAuthAccessToken, OAuthProvider, OAuthRefreshToken
from domain.shared.utils import utc_now


class FixedClock:
    def __init__(self):
        self.value = utc_now()

    def now(self):
        return self.value


class _Store:
    def __init__(self, link=None):
        self.saved = None
        self.links = {link.grant: link} if link else {}
        self.consumed = []

    def save(self, link):
        self.saved = link
        self.links[link.grant] = link

    def get(self, grant):
        return self.links.get(grant)

    def take(self, grant):
        # Atomic take: pop the link exactly once.
        link = self.links.pop(grant, None)
        if link is not None:
            self.consumed.append(grant)
        return link

    def consume(self, grant):
        self.consumed.append(grant)
        self.links.pop(grant, None)


class _PasswordHasher:
    def __init__(self, valid):
        self._valid = valid
        self.dummy_calls = 0

    def verify(self, plain, hashed):
        return self._valid

    def verify_against_dummy(self, password):
        self.dummy_calls += 1


class _GoogleLogin:
    def __init__(self, result=None):
        self.result = result or GoogleLoginResult(
            requires_2fa=False,
            access="access-token",
            refresh="refresh-token",
            bootstrap_user={"id": "user-123", "email": "password@example.com"},
        )
        self.executed_commands = []

    def execute(self, command):
        self.executed_commands.append(command)
        return self.result


def _google_command(**overrides):
    params = {
        "email": "password@example.com",
        "google_id": "google-new",
        "access_token": "google_access",
        "refresh_token": "google_refresh",
        "signup_role": AccountRole.PLANNER,
    }
    params.update(overrides)
    return GoogleLoginCommand(
        identity=ProviderIdentity(
            provider=OAuthProvider.GOOGLE,
            provider_user_id=params["google_id"],
            email=Email(params["email"]),
            first_name="Pass",
            last_name="User",
            email_verified=True,
        ),
        access_token=OAuthAccessToken(params["access_token"]),
        refresh_token=OAuthRefreshToken(params["refresh_token"])
        if params["refresh_token"]
        else None,
        expires_at=utc_now() + timedelta(seconds=3600),
        signup_role=params["signup_role"],
    )


def _pending_link(*, expires_at=None, command=None):
    now = utc_now()
    return PendingOAuthLink(
        grant="grant-123",
        command=command or _google_command(),
        created_at=now,
        expires_at=expires_at or (now + timedelta(minutes=5)),
    )


def _password_account() -> User:
    return User(
        id=uuid.uuid4(),
        email=Email("password@example.com"),
        password_hash=PasswordHash("pbkdf2_sha256$fake-hash"),
        first_name="Pass",
        last_name="User",
        role=UserRole.PLANNER,
        is_verified=True,
    )


def _use_case(*, store, account, hasher, google_login, clock):
    account_repository = Mock()
    account_repository.get_by_email.return_value = account
    return ConfirmOAuthLinkUseCase(
        pending_link_store=store,
        google_login_use_case=google_login,
        account_repository=account_repository,
        password_hasher=hasher,
        clock=clock,
    )


def test_confirms_link_and_consumes_grant_after_password_verification():
    clock = FixedClock()
    google_login = _GoogleLogin()
    store = _Store(link=_pending_link())
    use_case = _use_case(
        store=store,
        account=_password_account(),
        hasher=_PasswordHasher(valid=True),
        google_login=google_login,
        clock=clock,
    )

    result = use_case.execute(
        ConfirmOAuthLinkCommand(
            grant="grant-123",
            password=PlainPassword("CorrectPass1!"),
        )
    )

    assert result.access == "access-token"
    assert google_login.executed_commands
    authorized = google_login.executed_commands[0]
    assert authorized.step_up_password_verified is True
    assert authorized.identity.provider_user_id == "google-new"
    assert store.consumed == ["grant-123"]


def test_grant_is_single_use_after_successful_confirmation():
    clock = FixedClock()
    google_login = _GoogleLogin()
    store = _Store(link=_pending_link())
    use_case = _use_case(
        store=store,
        account=_password_account(),
        hasher=_PasswordHasher(valid=True),
        google_login=google_login,
        clock=clock,
    )

    result = use_case.execute(
        ConfirmOAuthLinkCommand(
            grant="grant-123",
            password=PlainPassword("CorrectPass1!"),
        )
    )
    assert result.access == "access-token"

    # A second confirmation of the same grant (double-submit / replay) must
    # fail closed: the grant was atomically claimed by the first request.
    with pytest.raises(OAuthLinkGrantInvalidError):
        use_case.execute(
            ConfirmOAuthLinkCommand(
                grant="grant-123",
                password=PlainPassword("CorrectPass1!"),
            )
        )

    assert len(google_login.executed_commands) == 1


def test_wrong_password_raises_and_keeps_grant():
    clock = FixedClock()
    google_login = _GoogleLogin()
    store = _Store(link=_pending_link())
    use_case = _use_case(
        store=store,
        account=_password_account(),
        hasher=_PasswordHasher(valid=False),
        google_login=google_login,
        clock=clock,
    )

    with pytest.raises(InvalidCredentialsError):
        use_case.execute(
            ConfirmOAuthLinkCommand(
                grant="grant-123",
                password=PlainPassword("WrongPass1!"),
            )
        )

    assert not google_login.executed_commands
    assert store.consumed == []
    assert store.links["grant-123"] is not None


def test_missing_account_raises_with_dummy_verify_timing():
    clock = FixedClock()
    google_login = _GoogleLogin()
    store = _Store(link=_pending_link())
    hasher = _PasswordHasher(valid=False)
    account_repository = Mock()
    account_repository.get_by_email.return_value = None
    use_case = ConfirmOAuthLinkUseCase(
        pending_link_store=store,
        google_login_use_case=google_login,
        account_repository=account_repository,
        password_hasher=hasher,
        clock=clock,
    )

    with pytest.raises(InvalidCredentialsError):
        use_case.execute(
            ConfirmOAuthLinkCommand(
                grant="grant-123",
                password=PlainPassword("Whatever1!"),
            )
        )

    assert hasher.dummy_calls == 1
    assert not google_login.executed_commands
    assert store.consumed == []


def test_passwordless_account_raises_with_dummy_verify_timing():
    clock = FixedClock()
    google_login = _GoogleLogin()
    store = _Store(link=_pending_link())
    hasher = _PasswordHasher(valid=False)
    passwordless = User(
        id=uuid.uuid4(),
        email=Email("password@example.com"),
        password_hash=None,
        first_name="Pass",
        last_name="User",
        role=UserRole.PLANNER,
        is_verified=True,
    )
    use_case = _use_case(
        store=store,
        account=passwordless,
        hasher=hasher,
        google_login=google_login,
        clock=clock,
    )

    with pytest.raises(InvalidCredentialsError):
        use_case.execute(
            ConfirmOAuthLinkCommand(
                grant="grant-123",
                password=PlainPassword("Whatever1!"),
            )
        )

    assert hasher.dummy_calls == 1
    assert not google_login.executed_commands


def test_missing_grant_raises_invalid():
    clock = FixedClock()
    google_login = _GoogleLogin()
    store = _Store(link=None)
    use_case = _use_case(
        store=store,
        account=_password_account(),
        hasher=_PasswordHasher(valid=True),
        google_login=google_login,
        clock=clock,
    )

    with pytest.raises(OAuthLinkGrantInvalidError):
        use_case.execute(
            ConfirmOAuthLinkCommand(
                grant="missing-grant",
                password=PlainPassword("CorrectPass1!"),
            )
        )

    assert not google_login.executed_commands
    assert store.consumed == []


def test_expired_grant_raises_and_is_consumed():
    clock = FixedClock()
    google_login = _GoogleLogin()
    store = _Store(link=_pending_link(expires_at=utc_now() - timedelta(minutes=1)))
    use_case = _use_case(
        store=store,
        account=_password_account(),
        hasher=_PasswordHasher(valid=True),
        google_login=google_login,
        clock=clock,
    )

    with pytest.raises(OAuthLinkGrantInvalidError):
        use_case.execute(
            ConfirmOAuthLinkCommand(
                grant="grant-123",
                password=PlainPassword("CorrectPass1!"),
            )
        )

    assert not google_login.executed_commands
    assert store.consumed == ["grant-123"]
