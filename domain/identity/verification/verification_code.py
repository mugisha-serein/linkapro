"""Verification code value object."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass, field

from .verification_errors import InvalidVerificationCode

# Version prefix for keyed digests. Digests without this prefix predate the
# keyed-HMAC hardening and were plain SHA-256.
_DIGEST_VERSION_PREFIX = "hmac-v1:"


@dataclass(frozen=True)
class VerificationCode:
    value: str = field(repr=False)

    def __post_init__(self) -> None:
        if not isinstance(self.value, str):
            raise InvalidVerificationCode("Verification code must be text")
        normalized = self.value.strip()
        if not normalized:
            raise InvalidVerificationCode("Verification code is required")
        if normalized != self.value:
            raise InvalidVerificationCode(
                "Verification code cannot have leading or trailing whitespace"
            )
        if any(ord(character) < 32 for character in normalized):
            raise InvalidVerificationCode(
                "Verification code cannot contain control characters"
            )
        if len(normalized) > 4096:
            raise InvalidVerificationCode("Verification code is too long")

    @classmethod
    def generate_numeric(cls, digits: int = 6) -> VerificationCode:
        if digits <= 0:
            raise InvalidVerificationCode("Verification code length must be positive")
        upper_bound = 10**digits
        return cls(f"{secrets.randbelow(upper_bound):0{digits}d}")

    def digest(self, *, key: bytes) -> str:
        """Keyed HMAC-SHA256 digest (peppered) with a version prefix.

        Verification codes are low-entropy, so an unkeyed hash would let anyone
        with a copy of the stored digests brute-force the code offline. The
        server-side ``key`` (pepper) prevents that; it is required, never
        defaulted, so no code path can silently fall back to plain SHA-256.
        """
        if not key:
            raise InvalidVerificationCode(
                "Verification code digest requires an HMAC key"
            )
        digest = hmac.new(key, self.value.encode("utf-8"), hashlib.sha256).hexdigest()
        return f"{_DIGEST_VERSION_PREFIX}{digest}"

    def matches_digest(self, digest: str, *, key: bytes) -> bool:
        """Compare against a stored digest in constant time.

        Keyed digests are compared against the recomputed keyed digest. Plain
        SHA-256 digests (created before the keyed-HMAC hardening) are still
        accepted in constant time so in-flight challenges survive a rolling
        deploy; new challenges are always keyed.
        """
        if digest.startswith(_DIGEST_VERSION_PREFIX):
            return hmac.compare_digest(digest, self.digest(key=key))
        return hmac.compare_digest(digest, self._legacy_digest())

    def _legacy_digest(self) -> str:
        return hashlib.sha256(self.value.encode("utf-8")).hexdigest()
