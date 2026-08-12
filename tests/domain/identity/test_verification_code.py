"""Tests for the keyed HMAC verification-code digest."""

import hashlib
import hmac

import pytest

from domain.identity.verification import VerificationCode
from domain.identity.verification.verification_code import _DIGEST_VERSION_PREFIX
from domain.identity.verification.verification_errors import InvalidVerificationCode

_CODE_KEY = b"test-verification-code-hmac-key"


def test_digest_requires_an_hmac_key():
    with pytest.raises(InvalidVerificationCode, match="HMAC key"):
        VerificationCode("123456").digest(key=b"")


def test_digest_is_versioned_and_keyed():
    code = VerificationCode("123456")
    digest = code.digest(key=_CODE_KEY)

    assert digest.startswith(_DIGEST_VERSION_PREFIX)
    raw = digest[len(_DIGEST_VERSION_PREFIX) :]
    expected = hmac.new(_CODE_KEY, b"123456", hashlib.sha256).hexdigest()
    assert raw == expected
    # Not the unsalted SHA-256 of the code.
    assert raw != hashlib.sha256(b"123456").hexdigest()


def test_digest_differs_across_keys_and_values():
    code_a = VerificationCode("123456")
    code_b = VerificationCode("654321")

    assert code_a.digest(key=_CODE_KEY) != code_a.digest(key=b"other-key")
    assert code_a.digest(key=_CODE_KEY) != code_b.digest(key=_CODE_KEY)
    # Deterministic for the same key and value.
    assert code_a.digest(key=_CODE_KEY) == code_a.digest(key=_CODE_KEY)


def test_matches_digest_with_correct_key():
    code = VerificationCode("123456")
    stored = code.digest(key=_CODE_KEY)

    assert code.matches_digest(stored, key=_CODE_KEY) is True
    assert VerificationCode("654321").matches_digest(stored, key=_CODE_KEY) is False
    assert code.matches_digest(stored, key=b"wrong-key") is False


def test_matches_digest_accepts_legacy_plain_sha256_digest():
    code = VerificationCode("123456")
    legacy_digest = hashlib.sha256(b"123456").hexdigest()

    # Pre-hardening challenges stored unprefixed SHA-256 digests; they must
    # still verify in constant time during a rolling deploy.
    assert code.matches_digest(legacy_digest, key=_CODE_KEY) is True
    assert (
        VerificationCode("654321").matches_digest(legacy_digest, key=_CODE_KEY) is False
    )
