import uuid
from unittest.mock import Mock

import pytest

from application.identity.account import ChangeEmailUseCase
from application.identity.account.change_email_command import ChangeEmailCommand
from application.identity.errors import (
    DuplicateUserError,
    InvalidCredentialsError,
    UserNotFoundError,
)
from application.identity.shared.ports import NullIdentityUnitOfWork
from domain.identity.account import (
    AccountStatus,
    User,
    UserEmailChanged,
    UserRole,
)
from domain.identity.credentials import (
    Email,
    PasswordHash,
    PlainPassword,
)
from domain.identity.shared import SecurityReason
from domain.identity.verification import VerificationPurpose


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


class FakeTokenService:
    def create_email_verification_token(self, user_id: str, challenge_id: str) -> str:
        return f"token:{user_id}:{challenge_id}"


class FakeSender:
    def __init__(self):
        self.sent = []

    def send_email_verification(self, *, to: str, token) -> None:
        self.sent.append((to, token))


def _user(
    *,
    email="old@example.com",
    password_hash: PasswordHash | None = PasswordHash("hash:CurrentPass1!"),  # noqa: B008
    status=AccountStatus.ACTIVE,
) -> User:
    return User(
        id=uuid.uuid4(),
        email=Email(email),
        password_hash=password_hash,
        first_name="Test",
        last_name="User",
        role=UserRole.PLANNER,
        status=status,
    )


def _use_case(
    *, user, sender=None, event_outbox=None, unit_of_work=None, repository=None
):
    account_repository = repository if repository is not None else Mock()
    account_repository.get_by_id.return_value = user
    if repository is None:
        account_repository.get_by_email.return_value = None
    account_repository.save.side_effect = lambda saved: saved
    challenge_repository = Mock()
    return (
        ChangeEmailUseCase(
            account_repository=account_repository,
            password_hasher=FakeHasher(),
            verification_challenge_repository=challenge_repository,
            token_service=FakeTokenService(),
            email_verification_sender=sender or FakeSender(),
            event_outbox=event_outbox or Mock(),
            unit_of_work=unit_of_work or NullIdentityUnitOfWork(),
            code_hmac_key=b"test-key",
        ),
        account_repository,
        challenge_repository,
    )


def test_change_email_changes_identity_issues_challenge_and_dispatches_event():
    user = _user()
    sender = FakeSender()
    event_outbox = Mock()
    unit_of_work = RecordingUnitOfWork()
    use_case, account_repository, challenge_repository = _use_case(
        user=user,
        sender=sender,
        event_outbox=event_outbox,
        unit_of_work=unit_of_work,
    )

    result = use_case.execute(
        ChangeEmailCommand(
            user_id=user.id,
            new_email=Email("new@example.com"),
            current_password=PlainPassword("CurrentPass1!"),
        )
    )

    assert user.email == Email("new@example.com")
    assert user.is_verified is False
    assert user.status is AccountStatus.PENDING_VERIFICATION
    assert user.auth_token_version == 1
    assert result.previous_email == "old@example.com"
    assert result.new_email == "new@example.com"

    saved_challenge = challenge_repository.save.call_args.args[0]
    assert saved_challenge.purpose is VerificationPurpose.EMAIL_CHANGE
    assert result.challenge_id == str(saved_challenge.id)

    assert len(sender.sent) == 1
    to, token = sender.sent[0]
    assert to == "new@example.com"
    assert str(saved_challenge.id) in token.reveal_for_email_verification()

    dispatched = [call.args[0] for call in event_outbox.dispatch.call_args_list]
    email_event = next(
        event for event in dispatched if isinstance(event, UserEmailChanged)
    )
    assert email_event.previous_email == Email("old@example.com")
    assert email_event.new_email == Email("new@example.com")
    assert email_event.verification_challenge_id == saved_challenge.id
    assert email_event.reason == SecurityReason("user requested email change")
    assert email_event.auth_token_version == 1

    assert unit_of_work.entered is True
    assert unit_of_work.committed is True
    assert unit_of_work.rolled_back is False
    assert account_repository.save.called


def test_change_email_rejects_wrong_current_password():
    user = _user()
    use_case, account_repository, _ = _use_case(user=user)

    with pytest.raises(InvalidCredentialsError, match="Invalid credentials"):
        use_case.execute(
            ChangeEmailCommand(
                user_id=user.id,
                new_email=Email("new@example.com"),
                current_password=PlainPassword("WrongPass1!"),
            )
        )

    account_repository.save.assert_not_called()


def test_change_email_requires_password_for_password_account():
    user = _user()
    use_case, account_repository, _ = _use_case(user=user)

    with pytest.raises(InvalidCredentialsError, match="Invalid credentials"):
        use_case.execute(
            ChangeEmailCommand(
                user_id=user.id,
                new_email=Email("new@example.com"),
                current_password=None,
            )
        )

    account_repository.save.assert_not_called()


def test_change_email_runs_dummy_verify_for_passwordless_account():
    user = _user(password_hash=None)
    use_case, account_repository, _ = _use_case(user=user)

    with pytest.raises(InvalidCredentialsError, match="Invalid credentials"):
        use_case.execute(
            ChangeEmailCommand(
                user_id=user.id,
                new_email=Email("new@example.com"),
                current_password=PlainPassword("Anything123!"),
            )
        )

    account_repository.save.assert_not_called()


def test_change_email_rejects_email_owned_by_another_account():
    user = _user()
    account_repository = Mock()
    account_repository.get_by_id.return_value = user
    account_repository.get_by_email.return_value = _user(email="new@example.com")
    use_case, _, _ = _use_case(user=user, repository=account_repository)

    with pytest.raises(DuplicateUserError, match="already exists"):
        use_case.execute(
            ChangeEmailCommand(
                user_id=user.id,
                new_email=Email("new@example.com"),
                current_password=PlainPassword("CurrentPass1!"),
            )
        )

    account_repository.save.assert_not_called()


def test_change_email_unknown_user_raises():
    use_case, _, _ = _use_case(user=None)
    use_case.account_repository.get_by_id.return_value = None

    with pytest.raises(UserNotFoundError, match="User not found"):
        use_case.execute(
            ChangeEmailCommand(
                user_id=uuid.uuid4(),
                new_email=Email("new@example.com"),
                current_password=PlainPassword("CurrentPass1!"),
            )
        )
