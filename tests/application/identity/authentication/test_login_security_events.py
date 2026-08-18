"""Login outcomes produce SecurityEvent audit records (failures and lockout).

Successful logins are recorded by the SecurityEventRecordingDispatcher from
the ``UserLoggedIn`` domain event; the use case itself only records the
outcomes the domain model cannot express (failed attempts and lockout).
"""

import uuid
from datetime import UTC, datetime
from unittest.mock import Mock

from application.identity.account_lockout import (
    AccountLockoutConfig,
    AccountLockoutService,
)
from application.identity.authentication import (
    AuthenticatedSessionIssuer,
    AuthenticationStatus,
    LoginWithPasswordUseCase,
)
from application.identity.authentication.login_with_password_command import (
    LoginUserCommand,
)
from domain.identity.account import User, UserRole
from domain.identity.authentication import FailedAttemptCounter
from domain.identity.credentials import Email, PasswordHash, PlainPassword
from domain.identity.security import SecurityEventType


class MemoryAuthenticationAttemptRepository:
    def __init__(self):
        self.counters = {}

    def load_failed_attempt_counter(self, account_key):
        return self.counters.get(account_key, FailedAttemptCounter())

    def save_failed_attempt_counter(
        self,
        account_key,
        counter,
        *,
        observation_window_seconds,
        lock_duration_seconds,
    ):
        self.counters[account_key] = counter

    def clear_failed_attempt_counter(self, account_key):
        self.counters.pop(account_key, None)


def _lockout_service(repository=None, *, max_failures=2):
    return AccountLockoutService(
        repository=repository or MemoryAuthenticationAttemptRepository(),
        config=AccountLockoutConfig(
            max_failures=max_failures,
            observation_window_seconds=900,
            lock_duration_seconds=600,
        ),
        now=lambda: datetime(2026, 1, 1, tzinfo=UTC),
    )


def _token_service():
    service = Mock()
    service.create_access_token.return_value = "access-token"
    service.create_refresh_token.return_value = "refresh-token"
    service.create_temp_token.return_value = "temp-token"
    return service


def _session_store():
    store = Mock()
    store.create_identity_session.return_value = "session-id"
    return store


class RecordingSecurityEventRepository:
    def __init__(self):
        self.events = []

    def append(self, event):
        self.events.append(event)

    def list_for_user(self, user_id, *, limit=50):
        return [event for event in self.events if event.user_id == user_id][:limit]


def _user(**overrides):
    fields = {
        "id": uuid.uuid4(),
        "email": Email("user@example.com"),
        "password_hash": PasswordHash("hashed"),
        "first_name": "Login",
        "last_name": "User",
        "role": UserRole.PLANNER,
        "is_active": True,
        "is_verified": True,
    }
    fields.update(overrides)
    return User(**fields)


def _use_case(
    account_repository,
    password_hasher,
    event_outbox,
    security_event_repository=None,
    account_lockout_service=None,
):
    return LoginWithPasswordUseCase(
        account_repository=account_repository,
        password_hasher=password_hasher,
        event_outbox=event_outbox,
        account_lockout_service=account_lockout_service or _lockout_service(),
        session_issuer=AuthenticatedSessionIssuer(
            _token_service(),
            _session_store(),
            mfa_challenge_repository=Mock(),
        ),
        security_event_repository=security_event_repository,
    )


def test_wrong_password_on_existing_user_records_login_failed_with_context():
    account_repository = Mock()
    password_hasher = Mock()
    password_hasher.verify.return_value = False
    event_outbox = Mock()
    repo = RecordingSecurityEventRepository()
    user = _user()
    account_repository.get_by_email.return_value = user

    decision = _use_case(
        account_repository, password_hasher, event_outbox, repo
    ).execute(
        LoginUserCommand(
            email=user.email,
            plain_password=PlainPassword("WrongPass1!"),
            ip_address="203.0.113.10",
            user_agent="Mozilla/5.0 audit-test",
            device_label="Test Laptop",
        )
    )

    assert decision.status is AuthenticationStatus.PASSWORD_MISMATCH
    assert len(repo.events) == 1
    event = repo.events[0]
    assert event.event_type is SecurityEventType.LOGIN_FAILED
    assert event.user_id == user.id
    assert event.ip_address == "203.0.113.10"
    assert event.user_agent == "Mozilla/5.0 audit-test"
    assert event.device_label == "Test Laptop"


def test_lockout_on_existing_user_records_login_locked():
    account_repository = Mock()
    password_hasher = Mock()
    password_hasher.verify.return_value = False
    event_outbox = Mock()
    repo = RecordingSecurityEventRepository()
    user = _user()
    account_repository.get_by_email.return_value = user
    attempts = MemoryAuthenticationAttemptRepository()

    use_case = _use_case(
        account_repository,
        password_hasher,
        event_outbox,
        repo,
        account_lockout_service=_lockout_service(attempts, max_failures=2),
    )
    cmd = LoginUserCommand(
        email=user.email,
        plain_password=PlainPassword("WrongPass1!"),
        ip_address="198.51.100.7",
    )

    use_case.execute(cmd)
    decision = use_case.execute(cmd)

    assert decision.status is AuthenticationStatus.LOCKED
    assert [event.event_type for event in repo.events] == [
        SecurityEventType.LOGIN_FAILED,
        SecurityEventType.LOGIN_LOCKED,
    ]
    assert repo.events[-1].user_id == user.id
    assert repo.events[-1].ip_address == "198.51.100.7"


def test_unknown_user_records_nothing():
    account_repository = Mock()
    account_repository.get_by_email.return_value = None
    password_hasher = Mock()
    event_outbox = Mock()
    repo = RecordingSecurityEventRepository()

    decision = _use_case(
        account_repository, password_hasher, event_outbox, repo
    ).execute(
        LoginUserCommand(
            email=Email("missing@example.com"),
            plain_password=PlainPassword("WrongPass1!"),
        )
    )

    assert decision.status is AuthenticationStatus.USER_NOT_FOUND
    assert repo.events == []


def test_successful_login_records_nothing_itself():
    # The domain event UserLoggedIn (dispatched on success) is what the
    # recording dispatcher turns into LOGIN_SUCCEEDED; the use case must not
    # double-record.
    account_repository = Mock()
    password_hasher = Mock()
    password_hasher.verify.return_value = True
    event_outbox = Mock()
    repo = RecordingSecurityEventRepository()
    user = _user()
    account_repository.get_by_email.return_value = user

    decision = _use_case(
        account_repository, password_hasher, event_outbox, repo
    ).execute(
        LoginUserCommand(
            email=user.email,
            plain_password=PlainPassword("StrongPass1!"),
        )
    )

    assert decision.status is AuthenticationStatus.AUTHENTICATED
    assert repo.events == []
    event_outbox.dispatch.assert_called_once()


def test_missing_repository_is_backwards_compatible():
    account_repository = Mock()
    password_hasher = Mock()
    password_hasher.verify.return_value = False
    event_outbox = Mock()
    user = _user()
    account_repository.get_by_email.return_value = user

    decision = _use_case(account_repository, password_hasher, event_outbox).execute(
        LoginUserCommand(
            email=user.email,
            plain_password=PlainPassword("WrongPass1!"),
        )
    )

    assert decision.status is AuthenticationStatus.PASSWORD_MISMATCH
