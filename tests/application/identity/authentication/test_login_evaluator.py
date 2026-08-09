"""Focused tests for the LoginEvaluator collaborator (T1 split)."""
import uuid
from unittest.mock import Mock

import pytest

from application.identity.authentication import AuthenticationStatus
from application.identity.authentication.login_evaluator import LoginEvaluator
from application.identity.authentication.token_session_issuer import TokenSessionIssuer
from domain.identity.account import AccountStatus, User, UserRole
from domain.identity.credentials import Email, PasswordHash, PlainPassword


_HASHED = PasswordHash("hashed")


def _user(*, status=None, password_hash=_HASHED, two_factor_enabled=False):
    return User(
        id=uuid.uuid4(),
        email=Email("evaluator@example.com"),
        password_hash=password_hash,
        first_name="Eval",
        last_name="User",
        role=UserRole.PLANNER,
        status=status,
        is_active=True,
        is_verified=True,
        two_factor_enabled=two_factor_enabled,
    )


def _evaluator(token_session_issuer=None):
    return LoginEvaluator(token_session_issuer or Mock(spec=TokenSessionIssuer))


def test_authentication_status_is_the_closed_live_set():
    # T2 audit: every enum value must be produced by a live flow. The dead
    # PROFILE_JOIN_FAILED and ROLE_CHECK_FAILED statuses were removed; if a new
    # status is added it must come with a producer and a view mapping.
    assert {status.value for status in AuthenticationStatus} == {
        "authenticated",
        "mfa_required",
        "invalid_credentials",
        "user_not_found",
        "password_mismatch",
        "inactive",
        "email_verification_required",
        "social_login_only",
        "invalid_temp_token",
        "invalid_mfa_code",
        "locked",
    }


def test_rejection_decision_maps_locked_status():
    user = _user(status=AccountStatus.LOCKED)
    from domain.identity.authentication import evaluate_authentication_eligibility

    decision = LoginEvaluator.rejection_decision(
        user, evaluate_authentication_eligibility(user)
    )
    assert decision is not None
    assert decision.status is AuthenticationStatus.LOCKED


def test_rejection_decision_collapses_other_denials_to_inactive():
    for status in (
        AccountStatus.SUSPENDED,
        AccountStatus.DEACTIVATED,
        AccountStatus.DEACTIVATED_PENDING_VERIFICATION,
    ):
        user = _user(status=status)
        from domain.identity.authentication import evaluate_authentication_eligibility

        decision = LoginEvaluator.rejection_decision(
            user, evaluate_authentication_eligibility(user)
        )
        assert decision is not None
        assert decision.status is AuthenticationStatus.INACTIVE


def test_rejection_decision_maps_email_unverified_status():
    user = _user(status=AccountStatus.PENDING_VERIFICATION)
    from domain.identity.authentication import evaluate_authentication_eligibility

    decision = LoginEvaluator.rejection_decision(
        user, evaluate_authentication_eligibility(user)
    )
    assert decision is not None
    assert decision.status is AuthenticationStatus.EMAIL_VERIFICATION_REQUIRED


def test_evaluate_password_login_defer_email_unverified_until_password_confirmed():
    user = _user(status=AccountStatus.PENDING_VERIFICATION)
    token_session_issuer = Mock(spec=TokenSessionIssuer)
    password_hasher = Mock()
    password_hasher.verify.return_value = True

    decision = _evaluator(token_session_issuer).evaluate_password_login(
        user,
        PlainPassword("StrongPass1!"),
        password_hasher,
    )

    assert decision.status is AuthenticationStatus.EMAIL_VERIFICATION_REQUIRED
    password_hasher.verify.assert_called_once()
    token_session_issuer.finalize_login.assert_not_called()


def test_evaluate_password_login_wrong_password_on_unverified_account_is_generic():
    # Anti-enumeration: without the correct password the unverified state is
    # never revealed — the response is a plain password mismatch.
    user = _user(status=AccountStatus.PENDING_VERIFICATION)
    password_hasher = Mock()
    password_hasher.verify.return_value = False

    decision = _evaluator(Mock(spec=TokenSessionIssuer)).evaluate_password_login(
        user,
        PlainPassword("WrongPass1!"),
        password_hasher,
    )

    assert decision.status is AuthenticationStatus.PASSWORD_MISMATCH
    password_hasher.verify.assert_called_once()


def test_evaluate_password_login_delegates_finalize_to_issuer():
    user = _user()
    token_session_issuer = Mock(spec=TokenSessionIssuer)
    token_session_issuer.finalize_login.return_value = Mock(
        status=AuthenticationStatus.AUTHENTICATED
    )
    password_hasher = Mock()
    password_hasher.verify.return_value = True

    evaluator = _evaluator(token_session_issuer)
    decision = evaluator.evaluate_password_login(
        user,
        PlainPassword("StrongPass1!"),
        password_hasher,
    )

    assert decision.status is AuthenticationStatus.AUTHENTICATED
    token_session_issuer.finalize_login.assert_called_once()


def test_evaluate_password_login_mismatch_does_not_finalize():
    user = _user()
    token_session_issuer = Mock(spec=TokenSessionIssuer)
    password_hasher = Mock()
    password_hasher.verify.return_value = False

    decision = _evaluator(token_session_issuer).evaluate_password_login(
        user,
        PlainPassword("WrongPass1!"),
        password_hasher,
    )

    assert decision.status is AuthenticationStatus.PASSWORD_MISMATCH
    token_session_issuer.finalize_login.assert_not_called()


def test_evaluate_password_login_passwordless_account_returns_social_login_only():
    user = _user(password_hash=None)
    token_session_issuer = Mock(spec=TokenSessionIssuer)

    decision = _evaluator(token_session_issuer).evaluate_password_login(
        user,
        PlainPassword("StrongPass1!"),
        Mock(),
    )

    assert decision.status is AuthenticationStatus.SOCIAL_LOGIN_ONLY
    token_session_issuer.finalize_login.assert_not_called()


def test_evaluate_oauth_login_delegates_finalize_to_issuer():
    user = _user()
    token_session_issuer = Mock(spec=TokenSessionIssuer)
    token_session_issuer.finalize_login.return_value = Mock(
        status=AuthenticationStatus.MFA_REQUIRED
    )

    decision = _evaluator(token_session_issuer).evaluate_oauth_login(user)

    assert decision.status is AuthenticationStatus.MFA_REQUIRED
    token_session_issuer.finalize_login.assert_called_once()


def test_evaluate_oauth_login_rejects_locked_account_before_finalize():
    user = _user(status=AccountStatus.LOCKED)
    token_session_issuer = Mock(spec=TokenSessionIssuer)

    decision = _evaluator(token_session_issuer).evaluate_oauth_login(user)

    assert decision.status is AuthenticationStatus.LOCKED
    token_session_issuer.finalize_login.assert_not_called()
