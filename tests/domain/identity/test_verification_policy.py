import uuid
from datetime import UTC, datetime, timedelta

import pytest

from domain.identity.account import User, UserRole
from domain.identity.credentials import Email, PasswordHash
from domain.identity.verification import (
    InvalidVerificationCode,
    UserVerified,
    VerificationAttemptFailed,
    VerificationChallengeExpired,
    VerificationChallengeExpiredEvent,
    VerificationChallengeIssued,
    VerificationChallengeSucceeded,
    VerificationCode,
    VerificationPolicy,
    VerificationPurpose,
    VerificationResendPolicy,
    VerificationResendTooSoon,
)

NOW = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)

_CODE_KEY = b"test-verification-code-hmac-key"


def _user() -> User:
    return User(
        id=uuid.uuid4(),
        email=Email("verify@example.com"),
        password_hash=PasswordHash("hash"),
        first_name="Verify",
        last_name="User",
        role=UserRole.PLANNER,
        is_verified=False,
    )


def test_verification_policy_issues_challenge_without_raw_code_event_data():
    policy = VerificationPolicy(
        ttl=timedelta(minutes=30),
        resend_cooldown=timedelta(minutes=5),
        code_key=_CODE_KEY,
    )
    code = VerificationCode("123456")

    challenge = policy.issue_challenge(
        user_id=uuid.uuid4(),
        purpose=VerificationPurpose.EMAIL,
        code=code,
        now=NOW,
    )

    assert challenge.code_digest == code.digest(key=_CODE_KEY)
    assert challenge.expires_at == NOW + timedelta(minutes=30)
    assert challenge.resend_available_at == NOW + timedelta(minutes=5)
    event = challenge.pull_events()[0]
    assert isinstance(event, VerificationChallengeIssued)
    assert event.purpose == VerificationPurpose.EMAIL
    assert not hasattr(event, "code")


def test_successful_challenge_allows_mark_verified_terminal_transition():
    user = _user()
    policy = VerificationPolicy(code_key=_CODE_KEY)
    code = VerificationCode("654321")
    challenge = policy.issue_challenge(
        user_id=user.id,
        purpose=VerificationPurpose.EMAIL,
        code=code,
        now=NOW,
    )
    challenge.pull_events()

    policy.verify_challenge(challenge, code, now=NOW + timedelta(minutes=1))
    user.mark_verified(challenge=challenge, now=NOW + timedelta(minutes=1))

    challenge_events = challenge.pull_events()
    user_events = user.pull_events()
    assert user.is_verified is True
    assert isinstance(challenge_events[0], VerificationChallengeSucceeded)
    assert isinstance(user_events[0], UserVerified)


def test_unsuccessful_challenge_cannot_mark_verified():
    user = _user()
    challenge = VerificationPolicy(code_key=_CODE_KEY).issue_challenge(
        user_id=user.id,
        purpose=VerificationPurpose.EMAIL,
        code=VerificationCode("123456"),
        now=NOW,
    )

    with pytest.raises(InvalidVerificationCode):
        user.mark_verified(challenge=challenge, now=NOW)


def test_failed_code_attempt_records_verification_attempt_failed_event():
    policy = VerificationPolicy(code_key=_CODE_KEY)
    challenge = policy.issue_challenge(
        user_id=uuid.uuid4(),
        purpose=VerificationPurpose.EMAIL,
        code=VerificationCode("123456"),
        now=NOW,
    )
    challenge.pull_events()

    with pytest.raises(InvalidVerificationCode):
        policy.verify_challenge(
            challenge,
            VerificationCode("999999"),
            now=NOW + timedelta(minutes=1),
        )

    assert challenge.failed_attempts == 1
    [event] = challenge.pull_events()
    assert isinstance(event, VerificationAttemptFailed)
    assert event.failed_attempts == 1
    assert event.challenge_id == challenge.id
    assert event.purpose == VerificationPurpose.EMAIL


def test_repeated_failed_attempts_record_running_count():
    policy = VerificationPolicy(code_key=_CODE_KEY)
    challenge = policy.issue_challenge(
        user_id=uuid.uuid4(),
        purpose=VerificationPurpose.EMAIL,
        code=VerificationCode("123456"),
        now=NOW,
    )
    challenge.pull_events()

    for attempt in range(1, 3):
        with pytest.raises(InvalidVerificationCode):
            policy.verify_challenge(
                challenge,
                VerificationCode("999999"),
                now=NOW + timedelta(minutes=attempt),
            )

    events = challenge.pull_events()
    assert [type(event) for event in events] == [
        VerificationAttemptFailed,
        VerificationAttemptFailed,
    ]
    assert [event.failed_attempts for event in events] == [1, 2]


def test_failed_attempt_does_not_record_success_event():
    policy = VerificationPolicy(code_key=_CODE_KEY)
    challenge = policy.issue_challenge(
        user_id=uuid.uuid4(),
        purpose=VerificationPurpose.EMAIL,
        code=VerificationCode("123456"),
        now=NOW,
    )
    challenge.pull_events()

    with pytest.raises(InvalidVerificationCode):
        policy.verify_challenge(
            challenge, VerificationCode("999999"), now=NOW + timedelta(minutes=1)
        )

    assert not any(
        isinstance(event, VerificationChallengeSucceeded)
        for event in challenge.pull_events()
    )


def test_expired_challenge_records_expiry_and_rejects_verification():
    policy = VerificationPolicy(ttl=timedelta(seconds=1), code_key=_CODE_KEY)
    challenge = policy.issue_challenge(
        user_id=uuid.uuid4(),
        purpose=VerificationPurpose.EMAIL,
        code=VerificationCode("123456"),
        now=NOW,
    )
    challenge.pull_events()

    with pytest.raises(VerificationChallengeExpired):
        policy.verify_challenge(
            challenge,
            VerificationCode("123456"),
            now=NOW + timedelta(seconds=2),
        )

    event = challenge.pull_events()[0]
    assert isinstance(event, VerificationChallengeExpiredEvent)


def test_resend_policy_enforces_cooldown_and_records_resend():
    policy = VerificationPolicy(
        resend_cooldown=timedelta(minutes=10), code_key=_CODE_KEY
    )
    resend_policy = VerificationResendPolicy(cooldown=timedelta(minutes=10))
    challenge = policy.issue_challenge(
        user_id=uuid.uuid4(),
        purpose=VerificationPurpose.EMAIL,
        code=VerificationCode("123456"),
        now=NOW,
    )
    challenge.pull_events()

    with pytest.raises(VerificationResendTooSoon):
        resend_policy.record_resend(challenge, now=NOW + timedelta(minutes=5))

    resend_policy.record_resend(challenge, now=NOW + timedelta(minutes=10))
    [event] = challenge.pull_events()
    assert event.resend_available_at == NOW + timedelta(minutes=20)


def test_keyless_policy_fails_closed_when_issuing_challenge():
    with pytest.raises(ValueError, match="HMAC key"):
        VerificationPolicy().issue_challenge(
            user_id=uuid.uuid4(),
            purpose=VerificationPurpose.EMAIL,
            code=VerificationCode("123456"),
            now=NOW,
        )
