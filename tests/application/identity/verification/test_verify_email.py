import uuid
from datetime import timedelta
from unittest.mock import Mock

import pytest

from application.identity.errors import InvalidCredentialsError, UserNotFoundError
from application.identity.verification import VerifyEmailUseCase
from application.identity.verification.verify_email_command import VerifyEmailCommand
from domain.identity.account import User, UserRole
from domain.identity.credentials import Email, PasswordHash
from domain.identity.verification import (
    EmailVerificationToken,
    UserVerified,
    VerificationChallengeExpiredEvent,
    VerificationChallengeSucceeded,
    VerificationCode,
    VerificationPolicy,
    VerificationPurpose,
)
from domain.shared.utils import utc_now

_CODE_KEY = b"test-verification-code-hmac-key"


def test_verify_email_marks_user_verified_and_dispatches_events():
    user = User(
        id=uuid.uuid4(),
        email=Email("verify@example.com"),
        password_hash=PasswordHash("hash"),
        first_name="Verify",
        last_name="User",
        role=UserRole.PLANNER,
        is_active=True,
        is_verified=False,
    )
    account_repository = Mock()
    account_repository.get_by_id.return_value = user
    challenge = VerificationPolicy(code_key=_CODE_KEY).issue_challenge(
        user_id=user.id,
        purpose=VerificationPurpose.EMAIL,
        code=VerificationCode("stored-code"),
    )
    challenge.pull_events()
    verification_challenge_repository = Mock()
    verification_challenge_repository.get.return_value = challenge
    token_service = Mock()
    token_service.verify_email_verification_token.return_value = str(challenge.id)
    event_outbox = Mock()

    VerifyEmailUseCase(
        account_repository=account_repository,
        verification_challenge_repository=verification_challenge_repository,
        token_service=token_service,
        event_outbox=event_outbox,
        code_hmac_key=_CODE_KEY,
    ).execute(
        VerifyEmailCommand(verification_token=EmailVerificationToken("email-token"))
    )

    assert user.is_verified is True
    verification_challenge_repository.save.assert_called_once_with(challenge)
    account_repository.save.assert_called_once_with(user)
    dispatched = [call.args[0] for call in event_outbox.dispatch.call_args_list]
    assert any(
        isinstance(event, VerificationChallengeSucceeded) for event in dispatched
    )
    assert any(isinstance(event, UserVerified) for event in dispatched)


def test_verify_email_rejects_invalid_token():
    token_service = Mock()
    token_service.verify_email_verification_token.return_value = None
    account_repository = Mock()
    verification_challenge_repository = Mock()
    event_outbox = Mock()

    with pytest.raises(
        InvalidCredentialsError, match="Invalid or expired verification token"
    ):
        VerifyEmailUseCase(
            account_repository=account_repository,
            verification_challenge_repository=verification_challenge_repository,
            token_service=token_service,
            event_outbox=event_outbox,
            code_hmac_key=_CODE_KEY,
        ).execute(
            VerifyEmailCommand(verification_token=EmailVerificationToken("bad-token"))
        )

    account_repository.get_by_id.assert_not_called()
    verification_challenge_repository.get.assert_not_called()
    event_outbox.dispatch.assert_not_called()


def test_verify_email_missing_user_raises_typed_error():
    token_service = Mock()
    challenge = VerificationPolicy(code_key=_CODE_KEY).issue_challenge(
        user_id=uuid.uuid4(),
        purpose=VerificationPurpose.EMAIL,
        code=VerificationCode("stored-code"),
    )
    challenge.pull_events()
    token_service.verify_email_verification_token.return_value = str(challenge.id)
    verification_challenge_repository = Mock()
    verification_challenge_repository.get.return_value = challenge
    account_repository = Mock()
    account_repository.get_by_id.return_value = None
    event_outbox = Mock()

    with pytest.raises(UserNotFoundError, match="User not found"):
        VerifyEmailUseCase(
            account_repository=account_repository,
            verification_challenge_repository=verification_challenge_repository,
            token_service=token_service,
            event_outbox=event_outbox,
            code_hmac_key=_CODE_KEY,
        ).execute(
            VerifyEmailCommand(verification_token=EmailVerificationToken("email-token"))
        )

    account_repository.save.assert_not_called()
    event_outbox.dispatch.assert_not_called()


def test_verify_email_dispatches_challenge_events_on_failure_path():
    user = User(
        id=uuid.uuid4(),
        email=Email("expired@example.com"),
        password_hash=PasswordHash("hash"),
        first_name="Expired",
        last_name="User",
        role=UserRole.PLANNER,
        is_active=True,
        is_verified=False,
    )
    account_repository = Mock()
    account_repository.get_by_id.return_value = user
    challenge = VerificationPolicy(code_key=_CODE_KEY).issue_challenge(
        user_id=user.id,
        purpose=VerificationPurpose.EMAIL,
        code=VerificationCode("stored-code"),
    )
    challenge.pull_events()
    # Force the challenge past its expiry so consume() -> ensure_usable() marks
    # it expired (recording VerificationChallengeExpired) and raises.
    challenge.expires_at = utc_now() - timedelta(seconds=1)
    verification_challenge_repository = Mock()
    verification_challenge_repository.get.return_value = challenge
    token_service = Mock()
    token_service.verify_email_verification_token.return_value = str(challenge.id)
    event_outbox = Mock()

    with pytest.raises(
        InvalidCredentialsError, match="Invalid or expired verification token"
    ):
        VerifyEmailUseCase(
            account_repository=account_repository,
            verification_challenge_repository=verification_challenge_repository,
            token_service=token_service,
            event_outbox=event_outbox,
            code_hmac_key=_CODE_KEY,
        ).execute(
            VerifyEmailCommand(verification_token=EmailVerificationToken("email-token"))
        )

    verification_challenge_repository.save.assert_called_once_with(challenge)
    account_repository.save.assert_not_called()
    dispatched = [call.args[0] for call in event_outbox.dispatch.call_args_list]
    assert any(
        isinstance(event, VerificationChallengeExpiredEvent) for event in dispatched
    )
    assert not any(isinstance(event, UserVerified) for event in dispatched)


def test_verify_email_uses_keyed_policy_from_wiring():
    """The use case must not silently fall back to a keyless policy."""
    user = User(
        id=uuid.uuid4(),
        email=Email("keyed@example.com"),
        password_hash=PasswordHash("hash"),
        first_name="Keyed",
        last_name="User",
        role=UserRole.PLANNER,
        is_active=True,
        is_verified=False,
    )
    account_repository = Mock()
    account_repository.get_by_id.return_value = user
    challenge = VerificationPolicy(code_key=_CODE_KEY).issue_challenge(
        user_id=user.id,
        purpose=VerificationPurpose.EMAIL,
        code=VerificationCode("stored-code"),
    )
    challenge.pull_events()
    verification_challenge_repository = Mock()
    verification_challenge_repository.get.return_value = challenge
    token_service = Mock()
    token_service.verify_email_verification_token.return_value = str(challenge.id)
    event_outbox = Mock()

    use_case = VerifyEmailUseCase(
        account_repository=account_repository,
        verification_challenge_repository=verification_challenge_repository,
        token_service=token_service,
        event_outbox=event_outbox,
        code_hmac_key=_CODE_KEY,
    )

    # The injected key must flow into the policy used by the flow.
    assert use_case.verification_policy.code_key == _CODE_KEY
    use_case.execute(
        VerifyEmailCommand(verification_token=EmailVerificationToken("email-token"))
    )
    assert user.is_verified is True


def test_verify_email_accepts_fully_configured_policy():
    """Callers may inject a whole VerificationPolicy instead of just the key."""
    injected_policy = VerificationPolicy(code_key=b"injected-policy-key")
    use_case = VerifyEmailUseCase(
        account_repository=Mock(),
        verification_challenge_repository=Mock(),
        token_service=Mock(),
        event_outbox=Mock(),
        verification_policy=injected_policy,
        code_hmac_key=b"different-key-should-lose",
    )

    assert use_case.verification_policy is injected_policy
