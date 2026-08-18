import uuid
from unittest.mock import Mock

import pytest

from application.identity.credentials import ChangePasswordUseCase, SetupPasswordUseCase
from application.identity.credentials.change_password_command import (
    ChangePasswordCommand,
)
from application.identity.credentials.setup_password_command import SetupPasswordCommand
from application.identity.errors import InvalidCredentialsError
from domain.identity.account import User, UserRole
from domain.identity.credentials import (
    Email,
    PasswordHash,
    PasswordHistory,
    PasswordReuseNotAllowed,
    PlainPassword,
    UserPasswordChanged,
    WeakPasswordError,
)


class FakeHasher:
    def hash(self, plain: PlainPassword) -> str:
        return f"hash:{plain.value}"

    def verify(self, plain: PlainPassword | str, hashed: PasswordHash) -> bool:
        value = plain.value if hasattr(plain, "value") else str(plain)
        return hashed.reveal_for_password_verification() == f"hash:{value}"

    def verify_against_dummy(self, password: PlainPassword) -> None:
        return None


class RecordingUnitOfWork:
    def __init__(self):
        self.entered = False
        self.committed = False
        self.rolled_back = False

    def __enter__(self):
        self.entered = True
        return self

    def __exit__(self, exc_type, exc, traceback):
        if exc_type is not None or not self.committed:
            self.rolled_back = True

    def commit(self):
        self.committed = True

    def rollback(self):
        self.rolled_back = True


class FakeRevokeAllSessionsUseCase:
    def __init__(self):
        self.calls = []

    def execute(self, *, user_id, reason="all_sessions_revoked"):
        self.calls.append({"user_id": user_id, "reason": reason})


def _user(
    password_hash: PasswordHash | None = PasswordHash(  # noqa: B008 - immutable value object
        "hash:CurrentPass1!"
    ),
) -> User:
    return User(
        id=uuid.uuid4(),
        email=Email("user@example.com"),
        password_hash=password_hash,
        first_name="Test",
        last_name="User",
        role=UserRole.PLANNER,
        is_verified=True,
    )


def test_change_password_validates_history_and_dispatches_entity_event():
    user = _user()
    account_repository = Mock()
    account_repository.get_by_id.return_value = user
    account_repository.get_password_history.return_value = PasswordHistory(
        [PasswordHash("hash:CurrentPass1!")]
    )
    account_repository.save.side_effect = lambda saved_user: saved_user
    event_outbox = Mock()
    revoke_all_sessions_use_case = FakeRevokeAllSessionsUseCase()
    unit_of_work = RecordingUnitOfWork()

    ChangePasswordUseCase(
        account_repository=account_repository,
        password_hasher=FakeHasher(),
        event_outbox=event_outbox,
        revoke_all_sessions_use_case=revoke_all_sessions_use_case,
        unit_of_work=unit_of_work,
    ).execute(
        ChangePasswordCommand(
            user_id=user.id,
            current_password=PlainPassword("CurrentPass1!"),
            new_password=PlainPassword("NextValidPass1!"),
        )
    )

    account_repository.save.assert_called_once_with(user)
    event = event_outbox.dispatch.call_args.args[0]
    assert user.password_hash == PasswordHash("hash:NextValidPass1!")
    assert isinstance(event, UserPasswordChanged)
    assert event.user_id == user.id
    assert revoke_all_sessions_use_case.calls == [
        {"user_id": user.id, "reason": "password_changed"}
    ]
    assert unit_of_work.entered is True
    assert unit_of_work.committed is True
    assert unit_of_work.rolled_back is False


def test_change_password_rejects_wrong_current_password():
    user = _user()
    account_repository = Mock()
    account_repository.get_by_id.return_value = user
    event_outbox = Mock()

    with pytest.raises(InvalidCredentialsError, match="Invalid credentials"):
        ChangePasswordUseCase(
            account_repository=account_repository,
            password_hasher=FakeHasher(),
            event_outbox=event_outbox,
            revoke_all_sessions_use_case=FakeRevokeAllSessionsUseCase(),
            unit_of_work=RecordingUnitOfWork(),
        ).execute(
            ChangePasswordCommand(
                user_id=user.id,
                current_password=PlainPassword("WrongPass1!"),
                new_password=PlainPassword("NextValidPass1!"),
            )
        )

    account_repository.save.assert_not_called()
    event_outbox.dispatch.assert_not_called()


def test_change_password_runs_dummy_verify_for_passwordless_account():
    # A password-less account (e.g. Google-only signup) must not short-circuit
    # the current-password check faster than a real verification, or the
    # response timing would leak whether the account has a password at all.
    user = _user(password_hash=None)
    account_repository = Mock()
    account_repository.get_by_id.return_value = user
    event_outbox = Mock()
    hasher = FakeHasher()
    dummy_calls = []
    original = hasher.verify_against_dummy

    def _recording_dummy(password):
        dummy_calls.append(password)
        return original(password)

    hasher.verify_against_dummy = _recording_dummy

    with pytest.raises(InvalidCredentialsError, match="Invalid credentials"):
        ChangePasswordUseCase(
            account_repository=account_repository,
            password_hasher=hasher,
            event_outbox=event_outbox,
            revoke_all_sessions_use_case=FakeRevokeAllSessionsUseCase(),
            unit_of_work=RecordingUnitOfWork(),
        ).execute(
            ChangePasswordCommand(
                user_id=user.id,
                current_password=PlainPassword("CurrentPass1!"),
                new_password=PlainPassword("NextValidPass1!"),
            )
        )

    assert dummy_calls == [PlainPassword("CurrentPass1!")]
    account_repository.save.assert_not_called()
    event_outbox.dispatch.assert_not_called()


def test_change_password_rejects_weak_new_password_before_hashing():
    user = _user()
    account_repository = Mock()
    account_repository.get_by_id.return_value = user
    event_outbox = Mock()

    with pytest.raises(WeakPasswordError):
        ChangePasswordUseCase(
            account_repository=account_repository,
            password_hasher=FakeHasher(),
            event_outbox=event_outbox,
            revoke_all_sessions_use_case=FakeRevokeAllSessionsUseCase(),
            unit_of_work=RecordingUnitOfWork(),
        ).execute(
            ChangePasswordCommand(
                user_id=user.id,
                current_password=PlainPassword("CurrentPass1!"),
                new_password=PlainPassword("weakpass"),
            )
        )

    account_repository.get_password_history.assert_not_called()
    account_repository.save.assert_not_called()


def test_setup_password_rejects_recently_used_password():
    user = _user(password_hash=None)
    account_repository = Mock()
    account_repository.get_by_id.return_value = user
    account_repository.get_password_history.return_value = PasswordHistory(
        [PasswordHash("hash:OldValidPass1!")]
    )
    event_outbox = Mock()

    with pytest.raises(PasswordReuseNotAllowed):
        SetupPasswordUseCase(
            account_repository=account_repository,
            password_hasher=FakeHasher(),
            event_outbox=event_outbox,
            revoke_all_sessions_use_case=FakeRevokeAllSessionsUseCase(),
            unit_of_work=RecordingUnitOfWork(),
        ).execute(
            SetupPasswordCommand(
                user_id=user.id,
                plain_password=PlainPassword("OldValidPass1!"),
            )
        )

    account_repository.save.assert_not_called()
    event_outbox.dispatch.assert_not_called()


def test_change_password_rejects_password_containing_account_email_local_part():
    user = _user()
    account_repository = Mock()
    account_repository.get_by_id.return_value = user
    event_outbox = Mock()

    with pytest.raises(WeakPasswordError, match="email"):
        ChangePasswordUseCase(
            account_repository=account_repository,
            password_hasher=FakeHasher(),
            event_outbox=event_outbox,
            revoke_all_sessions_use_case=FakeRevokeAllSessionsUseCase(),
            unit_of_work=RecordingUnitOfWork(),
        ).execute(
            ChangePasswordCommand(
                user_id=user.id,
                current_password=PlainPassword("CurrentPass1!"),
                # "user" (the email local part) appears inside this password.
                new_password=PlainPassword("User2024!!!!"),
            )
        )

    account_repository.get_password_history.assert_not_called()
    account_repository.save.assert_not_called()
    event_outbox.dispatch.assert_not_called()


def test_setup_password_rejects_common_password():
    user = _user(password_hash=None)
    account_repository = Mock()
    account_repository.get_by_id.return_value = user
    event_outbox = Mock()

    with pytest.raises(WeakPasswordError, match="common"):
        SetupPasswordUseCase(
            account_repository=account_repository,
            password_hasher=FakeHasher(),
            event_outbox=event_outbox,
            revoke_all_sessions_use_case=FakeRevokeAllSessionsUseCase(),
            unit_of_work=RecordingUnitOfWork(),
        ).execute(
            SetupPasswordCommand(
                user_id=user.id,
                plain_password=PlainPassword("Password123!"),
            )
        )

    account_repository.get_password_history.assert_not_called()
    account_repository.save.assert_not_called()
    event_outbox.dispatch.assert_not_called()


def test_setup_password_persists_and_returns_user_dto():
    user = _user(password_hash=None)
    account_repository = Mock()
    account_repository.get_by_id.return_value = user
    account_repository.get_password_history.return_value = PasswordHistory()
    account_repository.save.side_effect = lambda saved_user: saved_user
    event_outbox = Mock()
    revoke_all_sessions_use_case = FakeRevokeAllSessionsUseCase()
    unit_of_work = RecordingUnitOfWork()

    result = SetupPasswordUseCase(
        account_repository=account_repository,
        password_hasher=FakeHasher(),
        event_outbox=event_outbox,
        revoke_all_sessions_use_case=revoke_all_sessions_use_case,
        unit_of_work=unit_of_work,
    ).execute(
        SetupPasswordCommand(
            user_id=user.id,
            plain_password=PlainPassword("SetupValidPass1!"),
        )
    )

    assert result.id == user.id
    assert result.has_password is True
    assert user.password_hash == PasswordHash("hash:SetupValidPass1!")
    assert isinstance(event_outbox.dispatch.call_args.args[0], UserPasswordChanged)
    assert revoke_all_sessions_use_case.calls == [
        {"user_id": user.id, "reason": "password_setup"}
    ]
    assert unit_of_work.entered is True
    assert unit_of_work.committed is True
    assert unit_of_work.rolled_back is False


def test_change_password_rolls_back_unit_of_work_when_event_dispatch_fails():
    user = _user()
    account_repository = Mock()
    account_repository.get_by_id.return_value = user
    account_repository.get_password_history.return_value = PasswordHistory()
    account_repository.save.side_effect = lambda saved_user: saved_user
    event_outbox = Mock()
    event_outbox.dispatch.side_effect = RuntimeError("outbox unavailable")
    revoke_all_sessions_use_case = FakeRevokeAllSessionsUseCase()
    unit_of_work = RecordingUnitOfWork()

    with pytest.raises(RuntimeError, match="outbox unavailable"):
        ChangePasswordUseCase(
            account_repository=account_repository,
            password_hasher=FakeHasher(),
            event_outbox=event_outbox,
            revoke_all_sessions_use_case=revoke_all_sessions_use_case,
            unit_of_work=unit_of_work,
        ).execute(
            ChangePasswordCommand(
                user_id=user.id,
                current_password=PlainPassword("CurrentPass1!"),
                new_password=PlainPassword("NextValidPass1!"),
            )
        )

    assert unit_of_work.entered is True
    assert unit_of_work.committed is False
    assert unit_of_work.rolled_back is True
    # Revocation is a post-commit side effect: a failed transaction must not
    # have blacklisted any token families (Redis writes can't roll back).
    assert revoke_all_sessions_use_case.calls == []


def test_setup_password_commits_before_session_revocation_failure_propagates():
    user = _user(password_hash=None)
    account_repository = Mock()
    account_repository.get_by_id.return_value = user
    account_repository.get_password_history.return_value = PasswordHistory()
    account_repository.save.side_effect = lambda saved_user: saved_user
    revoke_all_sessions_use_case = Mock()
    revoke_all_sessions_use_case.execute.side_effect = RuntimeError(
        "session revocation failed"
    )
    unit_of_work = RecordingUnitOfWork()

    with pytest.raises(RuntimeError, match="session revocation failed"):
        SetupPasswordUseCase(
            account_repository=account_repository,
            password_hasher=FakeHasher(),
            event_outbox=Mock(),
            revoke_all_sessions_use_case=revoke_all_sessions_use_case,
            unit_of_work=unit_of_work,
        ).execute(
            SetupPasswordCommand(
                user_id=user.id,
                plain_password=PlainPassword("SetupValidPass1!"),
            )
        )

    # Revocation runs AFTER the DB commit (it cannot be rolled back), so the
    # password change itself is durable even though the post-commit side
    # effect raised. The auth_token_version rotation committed with the
    # password remains the invalidation backstop.
    assert unit_of_work.entered is True
    assert unit_of_work.committed is True
    assert unit_of_work.rolled_back is False
    assert user.password_hash == PasswordHash("hash:SetupValidPass1!")
