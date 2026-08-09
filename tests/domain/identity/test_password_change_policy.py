"""Tests for PasswordChangePolicy (T3) — the single collaborator that carries
the password-reuse check into User.change_password()."""

import pytest

from domain.identity.credentials import (
    PasswordChangePolicy,
    PasswordHash,
    PasswordHistory,
    PasswordReuseNotAllowed,
    PlainPassword,
)


def _verifier(candidate: PlainPassword, hashed: PasswordHash) -> bool:
    return hashed.reveal_for_password_verification() == f"hash:{candidate.value}"


def test_policy_rejects_recently_used_password():
    policy = PasswordChangePolicy(
        history=PasswordHistory([PasswordHash("hash:OldValidPass1!")]),
        candidate=PlainPassword("OldValidPass1!"),
        verifier=_verifier,
    )

    with pytest.raises(PasswordReuseNotAllowed, match="used recently"):
        policy.ensure_not_reused()


def test_policy_allows_a_new_password():
    policy = PasswordChangePolicy(
        history=PasswordHistory([PasswordHash("hash:OldValidPass1!")]),
        candidate=PlainPassword("BrandNewPass1!"),
        verifier=_verifier,
    )

    policy.ensure_not_reused()  # must not raise


def test_policy_checks_every_history_entry():
    policy = PasswordChangePolicy(
        history=PasswordHistory(
            [
                PasswordHash("hash:first"),
                PasswordHash("hash:second"),
                PasswordHash("hash:third"),
            ]
        ),
        candidate=PlainPassword("second"),
        verifier=_verifier,
    )

    with pytest.raises(PasswordReuseNotAllowed):
        policy.ensure_not_reused()


def test_partially_specified_policy_is_unrepresentable():
    # The "all or nothing" invariant is structural: omitting any of the three
    # required fields fails at construction rather than at a runtime
    # ValueError inside the aggregate.
    with pytest.raises(TypeError):
        PasswordChangePolicy(  # no verifier
            history=PasswordHistory(),
            candidate=PlainPassword("BrandNewPass1!"),
        )
