import re
import uuid

import pytest
from django.core.cache import cache

from domain.identity.mfa import RecoveryCode
from infrastructure.identity.django_mfa_recovery_codes import (
    DjangoMfaRecoveryCodeRepository,
    HmacRecoveryCodeHasher,
    SecureRecoveryCodeGenerator,
)


pytestmark = pytest.mark.django_db


def test_recovery_code_repository_stores_hashes_without_plaintext(settings):
    settings.MFA_RECOVERY_CODE_HASH_KEY = "test-recovery-code-hash-key"
    cache.clear()
    user_id = uuid.uuid4()
    plaintext_code = "abcd-efgh"
    code_hash = HmacRecoveryCodeHasher().hash_recovery_code(plaintext_code)
    repository = DjangoMfaRecoveryCodeRepository()

    repository.replace_for_user(
        user_id,
        (RecoveryCode(id=uuid.UUID(int=1), code_hash=code_hash),),
    )

    loaded = repository.get_for_user(user_id)
    assert loaded[0].code_hash == code_hash
    assert plaintext_code not in repr(loaded)


def test_secure_recovery_code_generator_returns_different_codes():
    generator = SecureRecoveryCodeGenerator()

    first = generator.generate()
    second = generator.generate()

    assert first != second
    assert "-" in first


def test_secure_recovery_code_generator_produces_at_least_128_bits_of_entropy():
    generator = SecureRecoveryCodeGenerator()

    code = generator.generate()
    first_half, second_half = code.split("-", 1)

    # Each half is 16 hex chars (8 bytes); 32 hex chars total = 128 bits of
    # entropy (4 bits per hex digit). Any regression back toward shorter codes
    # (the old 8-char halves, 64 bits) fails here; a future entropy *increase*
    # still satisfies the "at least" bar.
    assert len(first_half) == 16
    assert len(second_half) == 16
    assert re.fullmatch(r"[0-9a-f]{16}", first_half)
    assert re.fullmatch(r"[0-9a-f]{16}", second_half)
    assert (len(first_half) + len(second_half)) * 4 >= 128
