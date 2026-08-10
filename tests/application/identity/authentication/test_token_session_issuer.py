"""Focused tests for the TokenSessionIssuer collaborator (T1 split)."""
import uuid
from datetime import datetime, timezone
from unittest.mock import Mock

import pytest

from application.identity.authentication import AuthenticationStatus
from application.identity.authentication.token_session_issuer import TokenSessionIssuer
from domain.identity.account import User, UserRole
from domain.identity.credentials import Email, PasswordHash


def _token_service():
    service = Mock()
    service.create_access_token.return_value = "access-token"
    service.create_refresh_token.return_value = "refresh-token"
    service.create_temp_token.return_value = "temp-token"
    return service


def _session_store():
    store = Mock()
    store.create_identity_session.return_value = "session-id"
    return store


def _user():
    return User(
        id=uuid.uuid4(),
        email=Email("issuer@example.com"),
        password_hash=PasswordHash("hashed"),
        first_name="Issue",
        last_name="User",
        role=UserRole.PLANNER,
        is_active=True,
        is_verified=True,
    )


def _issuer(*, mfa_challenge_repository=None):
    return TokenSessionIssuer(
        _token_service(),
        _session_store(),
        mfa_challenge_repository=mfa_challenge_repository,
    )


def test_issue_authenticated_login_mints_session_and_token_pair():
    user = _user()
    issuer = _issuer()

    decision = issuer.issue_authenticated_login(user)

    assert decision.status is AuthenticationStatus.AUTHENTICATED
    assert decision.access_token == "access-token"
    assert decision.refresh_token == "refresh-token"
    issuer.session_store.create_identity_session.assert_called_once()
    issuer.token_service.create_access_token.assert_called_once()
    issuer.token_service.create_refresh_token.assert_called_once()


def test_issue_authenticated_login_propagates_step_up_claim():
    user = _user()
    issuer = _issuer()

    issuer.issue_authenticated_login(user, step_up=True)

    _, kwargs = issuer.token_service.create_access_token.call_args
    assert kwargs["step_up"] is True
    _, refresh_kwargs = issuer.token_service.create_refresh_token.call_args
    assert refresh_kwargs.get("step_up", False) is False


def test_finalize_login_without_mfa_mints_token_pair():
    user = _user()
    issuer = _issuer()
    eligibility = Mock(requires_mfa=False)

    decision = issuer.finalize_login(user, eligibility)

    assert decision.status is AuthenticationStatus.AUTHENTICATED
    assert decision.access_token == "access-token"
    issuer.token_service.create_access_token.assert_called_once()


def test_finalize_login_with_mfa_issues_challenge_and_temp_token():
    user = _user()
    mfa_challenge_repository = Mock()
    issuer = _issuer(mfa_challenge_repository=mfa_challenge_repository)
    eligibility = Mock(requires_mfa=True)

    decision = issuer.finalize_login(user, eligibility)

    assert decision.status is AuthenticationStatus.MFA_REQUIRED
    assert decision.temp_token == "temp-token"
    mfa_challenge_repository.save.assert_called_once()
    issuer.token_service.create_access_token.assert_not_called()


def test_finalize_login_with_mfa_missing_temp_token_raises():
    user = _user()
    token_service = _token_service()
    token_service.create_temp_token.return_value = ""
    issuer = TokenSessionIssuer(
        token_service,
        _session_store(),
        mfa_challenge_repository=Mock(),
    )

    with pytest.raises(RuntimeError, match="temp token"):
        issuer.finalize_login(user, Mock(requires_mfa=True))


def test_finalize_login_with_mfa_without_repository_raises():
    user = _user()
    issuer = _issuer(mfa_challenge_repository=None)

    with pytest.raises(ValueError, match="MFA challenge repository"):
        issuer.finalize_login(user, Mock(requires_mfa=True))
