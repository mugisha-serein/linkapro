"""Tests pinning the AuthenticatedSessionIssuer facade composition (T1 split)."""

import uuid
from unittest.mock import Mock

from application.identity.authentication import AuthenticatedSessionIssuer
from application.identity.authentication.login_evaluator import LoginEvaluator
from application.identity.authentication.token_session_issuer import TokenSessionIssuer
from domain.identity.account import User, UserRole
from domain.identity.credentials import Email, PasswordHash


def _user():
    return User(
        id=uuid.uuid4(),
        email=Email("facade@example.com"),
        password_hash=PasswordHash("hashed"),
        first_name="Facade",
        last_name="User",
        role=UserRole.PLANNER,
        is_active=True,
        is_verified=True,
    )


def test_facade_composes_both_collaborators():
    facade = AuthenticatedSessionIssuer(Mock(), Mock())

    assert isinstance(facade.login_evaluator, LoginEvaluator)
    assert isinstance(facade.token_session_issuer, TokenSessionIssuer)
    # The evaluator and the issuer are wired together (evaluator finalizes
    # through the issuer).
    assert facade.login_evaluator.token_session_issuer is facade.token_session_issuer


def test_facade_delegates_evaluate_oauth_login_to_evaluator():
    facade = AuthenticatedSessionIssuer(Mock(), Mock())
    user = _user()
    expected = Mock()
    facade.login_evaluator = Mock(spec=LoginEvaluator)
    facade.login_evaluator.evaluate_oauth_login.return_value = expected

    result = facade.evaluate_oauth_login(user)

    assert result is expected
    facade.login_evaluator.evaluate_oauth_login.assert_called_once_with(user)


def test_facade_delegates_issue_authenticated_login_to_issuer():
    facade = AuthenticatedSessionIssuer(Mock(), Mock())
    user = _user()
    expected = Mock()
    facade.token_session_issuer = Mock(spec=TokenSessionIssuer)
    facade.token_session_issuer.issue_authenticated_login.return_value = expected

    result = facade.issue_authenticated_login(user, step_up=True)

    assert result is expected
    facade.token_session_issuer.issue_authenticated_login.assert_called_once_with(
        user, step_up=True
    )


def test_facade_exposes_constructor_dependencies():
    token_service = Mock()
    session_store = Mock()
    mfa_challenge_repository = Mock()
    facade = AuthenticatedSessionIssuer(
        token_service,
        session_store,
        mfa_challenge_repository=mfa_challenge_repository,
    )

    assert facade.token_service is token_service
    assert facade.session_store is session_store
    assert facade.mfa_challenge_repository is mfa_challenge_repository
