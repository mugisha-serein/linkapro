import uuid
from datetime import UTC, datetime
from unittest.mock import Mock

import pytest

from application.identity.authorization import (
    AssignRoleUseCase,
    ReactivateAccountUseCase,
    RestoreAccountUseCase,
    SuspendAccountUseCase,
    UnlockAccountUseCase,
)
from application.identity.authorization.assign_role_command import AssignRoleCommand
from application.identity.authorization.reactivate_account_command import (
    ReactivateAccountCommand,
)
from application.identity.authorization.restore_account_command import (
    RestoreAccountCommand,
)
from application.identity.authorization.suspend_account_command import (
    SuspendAccountCommand,
)
from application.identity.authorization.unlock_account_command import (
    UnlockAccountCommand,
)
from domain.identity.account import (
    AccountStatus,
    User,
    UserActivated,
    UserRestored,
    UserRole,
    UserSuspended,
    UserUnlocked,
)
from domain.identity.authorization import (
    AccountAdministrationDenied,
    RoleAssignmentDenied,
    UserRoleChanged,
)
from domain.identity.credentials import Email, PasswordHash
from domain.identity.shared.security_reason import SecurityReason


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

    def commit(self):
        self.committed = True

    def rollback(self):
        self.rolled_back = True


def _user(*, role=UserRole.PLANNER, status=AccountStatus.ACTIVE) -> User:
    return User(
        id=uuid.uuid4(),
        email=Email(f"{uuid.uuid4()}@example.com"),
        password_hash=PasswordHash("hash"),
        first_name="Test",
        last_name="User",
        role=role,
        status=status,
        is_active=True,
        is_verified=True,
    )


def _repo(actor: User, target: User):
    repository = Mock()
    repository.get_by_id.side_effect = lambda user_id: {
        actor.id: actor,
        target.id: target,
    }.get(user_id)
    return repository


def test_assign_role_consults_policy_then_dispatches_recorded_event():
    actor = _user(role=UserRole.ADMIN)
    target = _user(role=UserRole.PLANNER)
    account_repository = _repo(actor, target)
    event_outbox = Mock()

    unit_of_work = RecordingUnitOfWork()
    AssignRoleUseCase(
        account_repository=account_repository,
        event_outbox=event_outbox,
        clock=FixedClock(),
        unit_of_work=unit_of_work,
    ).execute(
        AssignRoleCommand(
            actor_id=actor.id,
            target_user_id=target.id,
            new_role=UserRole.VENDOR,
            reason=SecurityReason("support request"),
        )
    )

    account_repository.save.assert_called_once_with(target)
    event = event_outbox.dispatch.call_args.args[0]
    assert target.role is UserRole.VENDOR
    assert isinstance(event, UserRoleChanged)
    assert event.actor_user_id == actor.id
    assert str(event.reason) == "support request"
    assert unit_of_work.entered is True
    assert unit_of_work.committed is True
    assert unit_of_work.rolled_back is False


def test_assign_role_rejects_unauthorized_actor():
    actor = _user(role=UserRole.PLANNER)
    target = _user(role=UserRole.PLANNER)
    account_repository = _repo(actor, target)
    event_outbox = Mock()

    with pytest.raises(RoleAssignmentDenied):
        AssignRoleUseCase(
            account_repository=account_repository,
            event_outbox=event_outbox,
            clock=FixedClock(),
            unit_of_work=RecordingUnitOfWork(),
        ).execute(
            AssignRoleCommand(
                actor_id=actor.id,
                target_user_id=target.id,
                new_role=UserRole.VENDOR,
            )
        )

    account_repository.save.assert_not_called()
    event_outbox.dispatch.assert_not_called()


def test_assign_role_forwards_real_new_role_to_policy():
    actor = _user(role=UserRole.ADMIN)
    target = _user(role=UserRole.PLANNER)
    account_repository = _repo(actor, target)

    seen = {}

    class RecordingPolicy:
        def ensure_can_assign(self, context):
            seen["context"] = context

    AssignRoleUseCase(
        account_repository=account_repository,
        event_outbox=Mock(),
        clock=FixedClock(),
        unit_of_work=RecordingUnitOfWork(),
        role_assignment_policy=RecordingPolicy(),
    ).execute(
        AssignRoleCommand(
            actor_id=actor.id,
            target_user_id=target.id,
            new_role=UserRole.VENDOR,
        )
    )

    assert seen["context"].new_role is UserRole.VENDOR


def test_suspend_account_rejects_non_admin_actor():
    actor = _user(role=UserRole.PLANNER)
    target = _user()
    account_repository = _repo(actor, target)
    event_outbox = Mock()

    with pytest.raises(AccountAdministrationDenied):
        SuspendAccountUseCase(
            account_repository=account_repository,
            event_outbox=event_outbox,
            clock=FixedClock(),
            unit_of_work=RecordingUnitOfWork(),
            revoke_all_sessions_use_case=Mock(),
        ).execute(
            SuspendAccountCommand(
                actor_id=actor.id,
                target_user_id=target.id,
                reason=SecurityReason("terms violation"),
            )
        )

    account_repository.save.assert_not_called()
    event_outbox.dispatch.assert_not_called()


def test_restore_account_uses_administer_policy_not_role_assignment():
    actor = _user(role=UserRole.ADMIN)
    target = _user(status=AccountStatus.SUSPENDED)
    account_repository = _repo(actor, target)

    calls = []

    class RecordingPolicy:
        def ensure_can_administer(self, policy_actor, policy_target):
            calls.append((policy_actor, policy_target))

    RestoreAccountUseCase(
        account_repository=account_repository,
        event_outbox=Mock(),
        clock=FixedClock(),
        unit_of_work=RecordingUnitOfWork(),
        account_administration_policy=RecordingPolicy(),
    ).execute(
        RestoreAccountCommand(
            actor_id=actor.id,
            target_user_id=target.id,
            reason="suspension lifted",
        )
    )

    assert calls == [(actor, target)]


def test_suspend_account_uses_actor_policy_and_records_actor_metadata():
    actor = _user(role=UserRole.ADMIN)
    target = _user()
    account_repository = _repo(actor, target)
    event_outbox = Mock()
    revoke_all_sessions_use_case = Mock()

    unit_of_work = RecordingUnitOfWork()
    SuspendAccountUseCase(
        account_repository=account_repository,
        event_outbox=event_outbox,
        clock=FixedClock(),
        unit_of_work=unit_of_work,
        revoke_all_sessions_use_case=revoke_all_sessions_use_case,
    ).execute(
        SuspendAccountCommand(
            actor_id=actor.id,
            target_user_id=target.id,
            reason=SecurityReason("terms violation"),
        )
    )

    event = event_outbox.dispatch.call_args.args[0]
    assert target.status is AccountStatus.SUSPENDED
    assert isinstance(event, UserSuspended)
    assert event.actor_user_id == actor.id
    assert str(event.reason) == "terms violation"
    revoke_all_sessions_use_case.execute.assert_called_once_with(
        user_id=target.id,
        reason="account_suspended",
    )
    assert unit_of_work.entered is True
    assert unit_of_work.committed is True
    assert unit_of_work.rolled_back is False


def test_admin_can_suspend_unverified_account():
    actor = _user(role=UserRole.ADMIN)
    target = _user(status=AccountStatus.PENDING_VERIFICATION)
    account_repository = _repo(actor, target)
    event_outbox = Mock()
    revoke_all_sessions_use_case = Mock()

    SuspendAccountUseCase(
        account_repository=account_repository,
        event_outbox=event_outbox,
        clock=FixedClock(),
        unit_of_work=RecordingUnitOfWork(),
        revoke_all_sessions_use_case=revoke_all_sessions_use_case,
    ).execute(
        SuspendAccountCommand(
            actor_id=actor.id,
            target_user_id=target.id,
            reason=SecurityReason("spam signup"),
        )
    )

    event = event_outbox.dispatch.call_args.args[0]
    assert target.status is AccountStatus.SUSPENDED_PENDING_VERIFICATION
    assert target.is_verified is False
    assert isinstance(event, UserSuspended)
    assert event.actor_user_id == actor.id
    revoke_all_sessions_use_case.execute.assert_called_once_with(
        user_id=target.id,
        reason="account_suspended",
    )


def test_reactivate_account_records_actor_metadata():
    actor = _user(role=UserRole.ADMIN)
    target = _user(status=AccountStatus.DEACTIVATED)
    account_repository = _repo(actor, target)
    event_outbox = Mock()
    unit_of_work = RecordingUnitOfWork()

    ReactivateAccountUseCase(
        account_repository=account_repository,
        event_outbox=event_outbox,
        clock=FixedClock(),
        unit_of_work=unit_of_work,
    ).execute(
        ReactivateAccountCommand(
            actor_id=actor.id,
            target_user_id=target.id,
            reason="appeal accepted",
        )
    )

    event = event_outbox.dispatch.call_args.args[0]
    assert target.status is AccountStatus.ACTIVE
    assert isinstance(event, UserActivated)
    assert event.actor_user_id == actor.id
    assert str(event.reason) == "appeal accepted"
    assert unit_of_work.entered is True
    assert unit_of_work.committed is True
    assert unit_of_work.rolled_back is False


def test_unlock_account_records_actor_metadata():
    actor = _user(role=UserRole.ADMIN)
    target = _user(status=AccountStatus.LOCKED)
    account_repository = _repo(actor, target)
    event_outbox = Mock()
    unit_of_work = RecordingUnitOfWork()

    UnlockAccountUseCase(
        account_repository=account_repository,
        event_outbox=event_outbox,
        clock=FixedClock(),
        unit_of_work=unit_of_work,
    ).execute(
        UnlockAccountCommand(
            actor_id=actor.id,
            target_user_id=target.id,
            reason="manual unlock",
        )
    )

    event = event_outbox.dispatch.call_args.args[0]
    assert target.status is AccountStatus.ACTIVE
    assert isinstance(event, UserUnlocked)
    assert event.actor_user_id == actor.id
    assert str(event.reason) == "manual unlock"
    assert unit_of_work.entered is True
    assert unit_of_work.committed is True
    assert unit_of_work.rolled_back is False


def test_restore_account_records_actor_metadata():
    actor = _user(role=UserRole.ADMIN)
    target = _user(status=AccountStatus.SUSPENDED)
    account_repository = _repo(actor, target)
    event_outbox = Mock()
    unit_of_work = RecordingUnitOfWork()

    RestoreAccountUseCase(
        account_repository=account_repository,
        event_outbox=event_outbox,
        clock=FixedClock(),
        unit_of_work=unit_of_work,
    ).execute(
        RestoreAccountCommand(
            actor_id=actor.id,
            target_user_id=target.id,
            reason="suspension lifted",
        )
    )

    event = event_outbox.dispatch.call_args.args[0]
    assert target.status is AccountStatus.ACTIVE
    assert isinstance(event, UserRestored)
    assert event.actor_user_id == actor.id
    assert str(event.reason) == "suspension lifted"
    assert unit_of_work.entered is True
    assert unit_of_work.committed is True
    assert unit_of_work.rolled_back is False


def test_restore_unverified_suspended_account_returns_to_pending():
    actor = _user(role=UserRole.ADMIN)
    target = _user(status=AccountStatus.SUSPENDED_PENDING_VERIFICATION)
    account_repository = _repo(actor, target)
    event_outbox = Mock()

    RestoreAccountUseCase(
        account_repository=account_repository,
        event_outbox=event_outbox,
        clock=FixedClock(),
        unit_of_work=RecordingUnitOfWork(),
    ).execute(
        RestoreAccountCommand(
            actor_id=actor.id,
            target_user_id=target.id,
            reason="spam appeal",
        )
    )

    event = event_outbox.dispatch.call_args.args[0]
    assert target.status is AccountStatus.PENDING_VERIFICATION
    assert target.is_verified is False
    assert isinstance(event, UserRestored)
    assert event.actor_user_id == actor.id


def test_suspend_rolls_back_unit_of_work_and_skips_revocation_when_outbox_fails():
    actor = _user(role=UserRole.ADMIN)
    target = _user()
    account_repository = _repo(actor, target)
    event_outbox = Mock()
    event_outbox.dispatch.side_effect = RuntimeError("outbox unavailable")
    revoke_all_sessions_use_case = Mock()
    unit_of_work = RecordingUnitOfWork()

    with pytest.raises(RuntimeError, match="outbox unavailable"):
        SuspendAccountUseCase(
            account_repository=account_repository,
            event_outbox=event_outbox,
            clock=FixedClock(),
            unit_of_work=unit_of_work,
            revoke_all_sessions_use_case=revoke_all_sessions_use_case,
        ).execute(
            SuspendAccountCommand(
                actor_id=actor.id,
                target_user_id=target.id,
                reason="terms violation",
            )
        )

    # The DB transaction is rolled back and, because revocation is a
    # post-commit side effect, no token families were blacklisted.
    assert unit_of_work.entered is True
    assert unit_of_work.committed is False
    assert unit_of_work.rolled_back is True
    revoke_all_sessions_use_case.execute.assert_not_called()
