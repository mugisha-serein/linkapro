import uuid
from types import SimpleNamespace

import pytest

from domain.identity.oauth import OAuthLinkingAction, OAuthLinkingPolicy, OAuthProvider


def _account(*, password_hash=None):
    return SimpleNamespace(id=uuid.uuid4(), password_hash=password_hash)


def _link(*, user_id, provider_user_id="google-123"):
    return SimpleNamespace(user_id=user_id, provider_user_id=provider_user_id)


def test_google_email_verification_is_trusted_only_when_explicitly_verified():
    policy = OAuthLinkingPolicy()

    assert policy.is_provider_email_verification_trusted(
        provider=OAuthProvider.GOOGLE,
        provider_email_verified=True,
    )
    # Fail closed: a missing claim is never trusted.
    assert not policy.is_provider_email_verification_trusted(
        provider=OAuthProvider.GOOGLE,
        provider_email_verified=None,
    )
    assert not policy.is_provider_email_verification_trusted(
        provider=OAuthProvider.GOOGLE,
        provider_email_verified=False,
    )


def test_existing_password_account_requires_step_up_before_auto_link():
    account = _account(password_hash="hash")
    decision = OAuthLinkingPolicy().decide(
        provider=OAuthProvider.GOOGLE,
        provider_user_id="google-123",
        account=account,
        provider_identity_link=None,
        existing_account_link=None,
        provider_email_verified=True,
    )

    assert decision.action is OAuthLinkingAction.LINK_EXISTING_ACCOUNT
    assert decision.step_up_required is True
    assert decision.can_existing_password_account_auto_link is False


def test_social_only_account_can_auto_link_without_step_up():
    account = _account(password_hash=None)
    decision = OAuthLinkingPolicy().decide(
        provider=OAuthProvider.GOOGLE,
        provider_user_id="google-123",
        account=account,
        provider_identity_link=None,
        existing_account_link=None,
        provider_email_verified=True,
    )

    assert decision.action is OAuthLinkingAction.LINK_EXISTING_ACCOUNT
    assert decision.step_up_required is False
    assert decision.can_existing_password_account_auto_link is True


@pytest.mark.parametrize("unverified", [None, False])
def test_unverified_email_never_allows_auto_link(unverified):
    account = _account(password_hash=None)
    decision = OAuthLinkingPolicy().decide(
        provider=OAuthProvider.GOOGLE,
        provider_user_id="google-123",
        account=account,
        provider_identity_link=None,
        existing_account_link=None,
        provider_email_verified=unverified,
    )

    assert decision.action is OAuthLinkingAction.LINK_EXISTING_ACCOUNT
    assert decision.provider_email_verification_trusted is False
    assert decision.can_existing_password_account_auto_link is False


def test_provider_identity_owned_by_another_account_is_explicit_decision():
    account = _account()
    decision = OAuthLinkingPolicy().decide(
        provider=OAuthProvider.GOOGLE,
        provider_user_id="google-123",
        account=account,
        provider_identity_link=_link(user_id=uuid.uuid4()),
        existing_account_link=None,
        provider_email_verified=True,
    )

    assert decision.action is OAuthLinkingAction.RELINK_PROVIDER_IDENTITY
    assert decision.provider_identity_owned_by_another_account is True


def test_existing_link_mismatch_is_rejected_by_policy():
    account = _account()

    with pytest.raises(ValueError, match="does not match"):
        OAuthLinkingPolicy().decide(
            provider=OAuthProvider.GOOGLE,
            provider_user_id="google-new",
            account=account,
            provider_identity_link=None,
            existing_account_link=_link(
                user_id=account.id, provider_user_id="google-old"
            ),
            provider_email_verified=True,
        )
