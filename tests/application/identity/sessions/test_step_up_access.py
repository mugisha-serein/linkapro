import uuid
from unittest.mock import Mock

import pytest

from application.identity.errors import InvalidCredentialsError, UserNotFoundError
from application.identity.sessions import StepUpAccessUseCase
from application.identity.shared.dtos import AccessTokenClaims, TokenBootstrapClaims
from domain.identity.account import User, UserRole
from domain.identity.credentials import Email, PasswordHash, PlainPassword


def _user(*, password_hash="pbkdf2_sha256$fake-hash", **kwargs):
    return User(
        id=kwargs.pop("user_id", uuid.uuid4()),
        email=kwargs.pop("email", Email("user@example.com")),
        password_hash=PasswordHash(password_hash) if password_hash else None,
        first_name="Step",
        last_name="Up",
        role=UserRole.PLANNER,
        is_verified=True,
        **kwargs,
    )


def _claims(user_id: str) -> AccessTokenClaims:
    return AccessTokenClaims(
        user_id=user_id,
        family="family-id",
        session_id="session-id",
        bootstrap_claims=TokenBootstrapClaims({"id": user_id}),
    )


def _use_case(*, user=None, password_valid=True, claims=None):
    account_repository = Mock()
    account_repository.get_by_id.return_value = user
    password_hasher = Mock()
    password_hasher.verify.return_value = password_valid
    token_service = Mock()
    if claims is not None:
        token_service.inspect_access_token.return_value = claims
    token_service.issue_step_up_token.return_value = "step-up-token"
    use_case = StepUpAccessUseCase(
        account_repository=account_repository,
        password_hasher=password_hasher,
        token_service=token_service,
    )
    return use_case, account_repository, password_hasher, token_service


def test_issues_step_up_token_after_password_verification():
    user = _user()
    claims = _claims(str(user.id))
    use_case, _, password_hasher, token_service = _use_case(user=user, claims=claims)

    result = use_case.execute(
        user_id=user.id,
        plain_password=PlainPassword("Str0ng!Pass"),
        original_token="access-token",
    )

    assert result == "step-up-token"
    password_hasher.verify.assert_called_once()
    token_service.inspect_access_token.assert_called_once_with(
        "access-token",
        context="step_up_token_issue",
    )
    request = token_service.issue_step_up_token.call_args.args[0]
    assert request.claims is claims
    assert request.jti


def test_rejects_wrong_password_without_issuing_token():
    user = _user()
    use_case, _, _password_hasher, token_service = _use_case(
        user=user,
        password_valid=False,
        claims=_claims(str(user.id)),
    )

    with pytest.raises(InvalidCredentialsError, match="Invalid credentials"):
        use_case.execute(
            user_id=user.id,
            plain_password=PlainPassword("Wrong!Pass1"),
            original_token="access-token",
        )

    token_service.issue_step_up_token.assert_not_called()


def test_passwordless_account_uses_dummy_verification_for_timing():
    user = _user(password_hash=None)
    use_case, _, password_hasher, token_service = _use_case(
        user=user,
        password_valid=False,
        claims=_claims(str(user.id)),
    )

    with pytest.raises(InvalidCredentialsError, match="Invalid credentials"):
        use_case.execute(
            user_id=user.id,
            plain_password=PlainPassword("Str0ng!Pass"),
            original_token="access-token",
        )

    password_hasher.verify_against_dummy.assert_called_once()
    token_service.issue_step_up_token.assert_not_called()


def test_unknown_user_raises_not_found():
    use_case, _, password_hasher, token_service = _use_case(user=None)

    with pytest.raises(UserNotFoundError):
        use_case.execute(
            user_id=uuid.uuid4(),
            plain_password=PlainPassword("Str0ng!Pass"),
            original_token="access-token",
        )

    password_hasher.verify.assert_not_called()
    token_service.issue_step_up_token.assert_not_called()


def test_rejects_token_bound_to_a_different_account():
    user = _user()
    use_case, _, _password_hasher, token_service = _use_case(
        user=user,
        claims=_claims(str(uuid.uuid4())),
    )

    with pytest.raises(InvalidCredentialsError, match="Token account mismatch"):
        use_case.execute(
            user_id=user.id,
            plain_password=PlainPassword("Str0ng!Pass"),
            original_token="access-token",
        )

    token_service.issue_step_up_token.assert_not_called()
