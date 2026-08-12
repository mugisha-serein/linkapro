"""Pure MFA policies — challenge lifecycle, recovery-code consumption, and
method enable/disable.

T4 split the single ``MfaPolicy`` class into three focused policies:

- ``MfaChallengePolicy`` — issuing/verifying challenges, TTL, attempt limits.
- ``RecoveryCodePolicy`` — consumption of single-use recovery codes.
- ``MfaMethodPolicy`` — which MFA methods may be enabled/disabled.

``MfaPolicy`` remains as a thin backward-compatible facade that delegates each
responsibility to the focused policy that owns it, so the pre-T4 public API
keeps working while new code depends on the focused classes.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import ClassVar

import pyotp

from .mfa_challenge import MfaChallenge
from .mfa_errors import MfaChallengeExpired
from .mfa_method import MfaMethod
from .recovery_code import RecoveryCode
from .totp_secret import TOTPSecret


def _validate_now(now: datetime) -> None:
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("Current time must be timezone-aware")


@dataclass(frozen=True)
class MfaVerificationResult:
    accepted: bool
    challenge: MfaChallenge


@dataclass(frozen=True)
class RecoveryCodeConsumptionResult:
    accepted: bool
    recovery_codes: tuple[RecoveryCode, ...]


@dataclass(frozen=True)
class MfaChallengePolicy:
    """Challenge lifecycle: issuance, TTL, attempt limits, and verification."""

    DEFAULT_CHALLENGE_TTL: ClassVar[timedelta] = timedelta(seconds=600)
    DEFAULT_MAX_ATTEMPTS: ClassVar[int] = 5

    challenge_ttl: timedelta = DEFAULT_CHALLENGE_TTL
    max_attempts: int = DEFAULT_MAX_ATTEMPTS

    def __post_init__(self) -> None:
        if self.challenge_ttl.total_seconds() <= 0:
            raise ValueError("MFA challenge_ttl must be positive")
        if self.max_attempts <= 0:
            raise ValueError("MFA max_attempts must be positive")

    def issue_challenge(
        self,
        *,
        user_id: uuid.UUID,
        method: MfaMethod,
        now: datetime,
    ) -> MfaChallenge:
        _validate_now(now)
        return MfaChallenge(
            id=uuid.uuid4(),
            user_id=user_id,
            method=method,
            issued_at=now,
            expires_at=now + self.challenge_ttl,
            max_attempts=self.max_attempts,
        )

    @classmethod
    def default_challenge_ttl(cls) -> timedelta:
        return cls.DEFAULT_CHALLENGE_TTL

    @classmethod
    def default_max_attempts(cls) -> int:
        return cls.DEFAULT_MAX_ATTEMPTS

    def challenge_ttl_seconds(self) -> int:
        return int(self.challenge_ttl.total_seconds())

    def remaining_challenge_ttl_seconds(
        self, challenge: MfaChallenge, *, now: datetime
    ) -> int:
        _validate_now(now)
        return max(int((challenge.expires_at - now).total_seconds()), 1)

    def verify_challenge(
        self,
        *,
        challenge: MfaChallenge,
        accepted: bool,
        now: datetime,
    ) -> MfaVerificationResult:
        _validate_now(now)
        try:
            can_attempt = challenge.can_attempt(now=now)
        except MfaChallengeExpired:
            return MfaVerificationResult(False, challenge)
        if challenge.method is not MfaMethod.TOTP or not can_attempt:
            return MfaVerificationResult(False, challenge)
        if accepted:
            return MfaVerificationResult(True, challenge.consume(now=now))
        return MfaVerificationResult(False, challenge.record_failed_attempt())

    def verify_totp(
        self,
        *,
        challenge: MfaChallenge,
        secret: TOTPSecret,
        token: str,
        now: datetime,
    ) -> MfaVerificationResult:
        accepted = pyotp.TOTP(secret.reveal_for_totp_verification()).verify(
            token, for_time=now
        )
        return self.verify_challenge(
            challenge=challenge,
            accepted=accepted,
            now=now,
        )


class RecoveryCodePolicy:
    """Consumption of single-use recovery codes."""

    @staticmethod
    def consume_recovery_code(
        *,
        recovery_codes: Iterable[RecoveryCode],
        presented_code: str,
        hash_code: Callable[[str], str],
        now: datetime,
    ) -> RecoveryCodeConsumptionResult:
        _validate_now(now)
        presented_hash = hash_code(presented_code)
        updated_codes = []
        accepted = False
        for recovery_code in recovery_codes:
            if not accepted and recovery_code.matches(presented_hash):
                if recovery_code.is_used:
                    return RecoveryCodeConsumptionResult(False, tuple(recovery_codes))
                updated_codes.append(recovery_code.consume(now=now))
                accepted = True
            else:
                updated_codes.append(recovery_code)
        return RecoveryCodeConsumptionResult(accepted, tuple(updated_codes))


class MfaMethodPolicy:
    """Which MFA methods may be enabled or disabled for an account."""

    @staticmethod
    def can_enable_method(method: MfaMethod, *, already_enabled: bool) -> bool:
        if method is not MfaMethod.TOTP:
            raise ValueError("Unsupported MFA method")
        return not already_enabled

    @staticmethod
    def can_disable_method(method: MfaMethod, *, enabled: bool) -> bool:
        if method is not MfaMethod.TOTP:
            raise ValueError("Unsupported MFA method")
        return enabled


@dataclass(frozen=True)
class MfaPolicy:
    """Backward-compatible facade over the three focused MFA policies (T4).

    Deprecated: prefer ``MfaChallengePolicy``, ``RecoveryCodePolicy``, or
    ``MfaMethodPolicy`` depending on the operation. This class keeps the
    pre-T4 public API working and delegates each responsibility to the
    focused policy that owns it.
    """

    challenge_ttl: timedelta = MfaChallengePolicy.DEFAULT_CHALLENGE_TTL
    max_attempts: int = MfaChallengePolicy.DEFAULT_MAX_ATTEMPTS

    def __post_init__(self) -> None:
        # Delegate validation to the focused policy so the two cannot drift.
        MfaChallengePolicy(
            challenge_ttl=self.challenge_ttl, max_attempts=self.max_attempts
        )

    def _challenge_policy(self) -> MfaChallengePolicy:
        return MfaChallengePolicy(
            challenge_ttl=self.challenge_ttl,
            max_attempts=self.max_attempts,
        )

    def issue_challenge(
        self,
        *,
        user_id: uuid.UUID,
        method: MfaMethod,
        now: datetime,
    ) -> MfaChallenge:
        return self._challenge_policy().issue_challenge(
            user_id=user_id,
            method=method,
            now=now,
        )

    @classmethod
    def default_challenge_ttl(cls) -> timedelta:
        return MfaChallengePolicy.DEFAULT_CHALLENGE_TTL

    @classmethod
    def default_max_attempts(cls) -> int:
        return MfaChallengePolicy.DEFAULT_MAX_ATTEMPTS

    def challenge_ttl_seconds(self) -> int:
        return int(self.challenge_ttl.total_seconds())

    def remaining_challenge_ttl_seconds(
        self, challenge: MfaChallenge, *, now: datetime
    ) -> int:
        return self._challenge_policy().remaining_challenge_ttl_seconds(
            challenge, now=now
        )

    def verify_challenge(
        self,
        *,
        challenge: MfaChallenge,
        accepted: bool,
        now: datetime,
    ) -> MfaVerificationResult:
        return self._challenge_policy().verify_challenge(
            challenge=challenge,
            accepted=accepted,
            now=now,
        )

    def verify_totp(
        self,
        *,
        challenge: MfaChallenge,
        secret: TOTPSecret,
        token: str,
        now: datetime,
    ) -> MfaVerificationResult:
        return self._challenge_policy().verify_totp(
            challenge=challenge,
            secret=secret,
            token=token,
            now=now,
        )

    def consume_recovery_code(
        self,
        *,
        recovery_codes: Iterable[RecoveryCode],
        presented_code: str,
        hash_code: Callable[[str], str],
        now: datetime,
    ) -> RecoveryCodeConsumptionResult:
        return RecoveryCodePolicy.consume_recovery_code(
            recovery_codes=recovery_codes,
            presented_code=presented_code,
            hash_code=hash_code,
            now=now,
        )

    @staticmethod
    def can_enable_method(method: MfaMethod, *, already_enabled: bool) -> bool:
        return MfaMethodPolicy.can_enable_method(
            method, already_enabled=already_enabled
        )

    @staticmethod
    def can_disable_method(method: MfaMethod, *, enabled: bool) -> bool:
        return MfaMethodPolicy.can_disable_method(method, enabled=enabled)
