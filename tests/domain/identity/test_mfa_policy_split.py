"""Tests for the T4 split: MfaChallengePolicy, RecoveryCodePolicy, and
MfaMethodPolicy — plus the MfaPolicy facade that delegates to them so the
pre-T4 public API keeps working."""

import uuid
from datetime import datetime, timedelta

import pyotp
import pytest

from domain.identity.mfa import (
    MfaChallengePolicy,
    MfaMethod,
    MfaMethodPolicy,
    MfaPolicy,
    RecoveryCode,
    RecoveryCodePolicy,
    TOTPSecret,
)
from domain.identity.shared import SystemClock


def test_challenge_policy_issues_and_verifies_totp():
    now = SystemClock().now()
    secret = TOTPSecret(pyotp.random_base32())
    token = pyotp.TOTP(secret.reveal_for_totp_verification()).at(now)
    policy = MfaChallengePolicy(challenge_ttl=timedelta(minutes=3), max_attempts=5)
    challenge = policy.issue_challenge(
        user_id=uuid.uuid4(),
        method=MfaMethod.TOTP,
        now=now,
    )

    result = policy.verify_totp(
        challenge=challenge, secret=secret, token=token, now=now
    )

    assert result.accepted is True
    assert result.challenge.consumed_at == now
    assert policy.challenge_ttl_seconds() == 180


def test_challenge_policy_defaults_and_remaining_ttl():
    policy = MfaChallengePolicy()
    now = SystemClock().now()
    challenge = policy.issue_challenge(
        user_id=uuid.uuid4(), method=MfaMethod.TOTP, now=now
    )

    assert MfaChallengePolicy.default_challenge_ttl() == timedelta(seconds=600)
    assert MfaChallengePolicy.default_max_attempts() == 5
    assert (
        policy.remaining_challenge_ttl_seconds(
            challenge,
            now=now + timedelta(seconds=100),
        )
        == 500
    )


def test_challenge_policy_rejects_naive_now():
    with pytest.raises(ValueError, match="timezone-aware"):
        MfaChallengePolicy().issue_challenge(
            user_id=uuid.uuid4(),
            method=MfaMethod.TOTP,
            now=datetime(2025, 1, 1),  # noqa: DTZ001 - naive now must be rejected
        )


def test_challenge_policy_rejects_invalid_configuration():
    with pytest.raises(ValueError, match="challenge_ttl"):
        MfaChallengePolicy(challenge_ttl=timedelta(seconds=0))
    with pytest.raises(ValueError, match="max_attempts"):
        MfaChallengePolicy(max_attempts=0)


def test_recovery_code_policy_consumes_single_use_codes():
    now = SystemClock().now()
    recovery_code = RecoveryCode(id=uuid.uuid4(), code_hash="hashed-code")

    first = RecoveryCodePolicy.consume_recovery_code(
        recovery_codes=[recovery_code],
        presented_code="code",
        hash_code=lambda value: "hashed-code",
        now=now,
    )
    second = RecoveryCodePolicy.consume_recovery_code(
        recovery_codes=first.recovery_codes,
        presented_code="code",
        hash_code=lambda value: "hashed-code",
        now=now + timedelta(seconds=1),
    )

    assert first.accepted is True
    assert first.recovery_codes[0].used_at == now
    assert second.accepted is False
    assert second.recovery_codes[0].used_at == now


def test_method_policy_controls_enable_disable():
    assert (
        MfaMethodPolicy.can_enable_method(MfaMethod.TOTP, already_enabled=False) is True
    )
    assert (
        MfaMethodPolicy.can_enable_method(MfaMethod.TOTP, already_enabled=True) is False
    )
    assert MfaMethodPolicy.can_disable_method(MfaMethod.TOTP, enabled=True) is True
    assert MfaMethodPolicy.can_disable_method(MfaMethod.TOTP, enabled=False) is False

    with pytest.raises(ValueError, match="Unsupported MFA method"):
        MfaMethodPolicy.can_enable_method(object(), already_enabled=False)
    with pytest.raises(ValueError, match="Unsupported MFA method"):
        MfaMethodPolicy.can_disable_method(object(), enabled=True)


def test_mfa_policy_facade_delegates_to_focused_policies():
    now = SystemClock().now()
    facade = MfaPolicy(challenge_ttl=timedelta(minutes=3), max_attempts=5)
    focused = MfaChallengePolicy(challenge_ttl=timedelta(minutes=3), max_attempts=5)
    user_id = uuid.uuid4()

    facade_challenge = facade.issue_challenge(
        user_id=user_id,
        method=MfaMethod.TOTP,
        now=now,
    )
    focused_challenge = focused.issue_challenge(
        user_id=user_id,
        method=MfaMethod.TOTP,
        now=now,
    )

    assert facade_challenge.expires_at == focused_challenge.expires_at
    assert facade_challenge.max_attempts == focused_challenge.max_attempts
    assert facade.challenge_ttl_seconds() == focused.challenge_ttl_seconds()
    assert facade.default_challenge_ttl() == MfaChallengePolicy.default_challenge_ttl()
    assert facade.default_max_attempts() == MfaChallengePolicy.default_max_attempts()

    code = RecoveryCode(id=uuid.uuid4(), code_hash="hashed-code")
    facade_result = facade.consume_recovery_code(
        recovery_codes=[code],
        presented_code="code",
        hash_code=lambda value: "hashed-code",
        now=now,
    )
    focused_result = RecoveryCodePolicy.consume_recovery_code(
        recovery_codes=[code],
        presented_code="code",
        hash_code=lambda value: "hashed-code",
        now=now,
    )
    assert facade_result.accepted == focused_result.accepted

    assert facade.can_enable_method(
        MfaMethod.TOTP, already_enabled=False
    ) is MfaMethodPolicy.can_enable_method(MfaMethod.TOTP, already_enabled=False)
    assert facade.can_disable_method(
        MfaMethod.TOTP, enabled=True
    ) is MfaMethodPolicy.can_disable_method(MfaMethod.TOTP, enabled=True)
