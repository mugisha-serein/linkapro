import uuid
from datetime import UTC, datetime
from unittest.mock import Mock

import pytest

from application.identity.account import DeactivateAccountUseCase
from application.identity.account.deactivate_account_command import DeactivateUserCommand
from application.identity.errors import UserNotFoundError
from domain.identity.account import User, UserDeactivated, UserRole
from domain.identity.credentials import Email, PasswordHash


class FixedClock:
    def now(self):
        return datetime(2026, 1, 1, tzinfo=UTC)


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
        return None

    def commit(self):
        self.committed = True

    def rollback(self):
        self.rolled_back = True


def test_deactivate_account_persists_and_dispatches_actor_metadata():
    account_repository = Mock()
    event_outbox = Mock()
    actor_id = uuid.uuid4()
    actor = User(
        id=actor_id,
        email=Email("admin@example.com"),
        password_hash=PasswordHash("hash"),
        first_name="Admin",
        last_name="User",
        role=UserRole.ADMIN,
        is_active=True,
        is_verified=True,
    )
    user = User(
        id=uuid.uuid4(),
        email=Email("user@example.com"),
        password_hash=PasswordHash("hash"),
        first_name="Active",
        last_name="User",
        role=UserRole.PLANNER,
        is_active=True,
        is_verified=True,
    )
    account_repository.get_by_id.side_effect = lambda user_id: {
        actor.id: actor,
        user.id: user,
    }.get(user_id)
    revoke_all_sessions_use_case = Mock()

    unit_of_work = RecordingUnitOfWork()
    DeactivateAccountUseCase(
        account_repository=account_repository,
        event_outbox=event_outbox,
        clock=FixedClock(),
        unit_of_work=unit_of_work,
        revoke_all_sessions_use_case=revoke_all_sessions_use_case,
    ).execute(
        DeactivateUserCommand(
            user_id=user.id,
            actor_id=actor_id,
            reason="manual admin deactivation",
        )
    )

    account_repository.save.assert_called_once_with(user)
    event = event_outbox.dispatch.call_args.args[0]
    assert isinstance(event, UserDeactivated)
    assert event.user_id == user.id
    assert event.actor_user_id == actor_id
    assert str(event.reason) == "manual admin deactivation"
    assert event.occurred_at == datetime(2026, 1, 1, tzinfo=UTC)
    revoke_all_sessions_use_case.execute.assert_called_once_with(
        user_id=user.id,
        reason="account_deactivated",
    )
    assert unit_of_work.entered is True
    assert unit_of_work.committed is True
    assert unit_of_work.rolled_back is False


def test_deactivate_account_missing_user_raises_typed_error():
    account_repository = Mock()
    account_repository.get_by_id.return_value = None
    event_outbox = Mock()

    with pytest.raises(UserNotFoundError, match="User not found"):
        DeactivateAccountUseCase(
            account_repository=account_repository,
            event_outbox=event_outbox,
            clock=FixedClock(),
            unit_of_work=RecordingUnitOfWork(),
            revoke_all_sessions_use_case=Mock(),
        ).execute(DeactivateUserCommand(user_id=uuid.uuid4()))

    account_repository.save.assert_not_called()
    event_outbox.dispatch.assert_not_called()


def test_deactivate_rolls_back_unit_of_work_and_skips_revocation_when_outbox_fails():
    account_repository = Mock()
    event_outbox = Mock()
    event_outbox.dispatch.side_effect = RuntimeError("outbox unavailable")
    actor_id = uuid.uuid4()
    actor = User(
        id=actor_id,
        email=Email("admin@example.com"),
        password_hash=PasswordHash("hash"),
        first_name="Admin",
        last_name="User",
        role=UserRole.ADMIN,
        is_active=True,
        is_verified=True,
    )
    user = User(
        id=uuid.uuid4(),
        email=Email("user@example.com"),
        password_hash=PasswordHash("hash"),
        first_name="Active",
        last_name="User",
        role=UserRole.PLANNER,
        is_active=True,
        is_verified=True,
    )
    account_repository.get_by_id.side_effect = lambda user_id: {
        actor.id: actor,
        user.id: user,
    }.get(user_id)
    revoke_all_sessions_use_case = Mock()
    unit_of_work = RecordingUnitOfWork()

    with pytest.raises(RuntimeError, match="outbox unavailable"):
        DeactivateAccountUseCase(
            account_repository=account_repository,
            event_outbox=event_outbox,
            clock=FixedClock(),
            unit_of_work=unit_of_work,
            revoke_all_sessions_use_case=revoke_all_sessions_use_case,
        ).execute(
            DeactivateUserCommand(
                user_id=user.id,
                actor_id=actor_id,
                reason="manual admin deactivation",
            )
        )

    assert unit_of_work.entered is True
    assert unit_of_work.committed is False
    assert unit_of_work.rolled_back is True
    revoke_all_sessions_use_case.execute.assert_not_called()
