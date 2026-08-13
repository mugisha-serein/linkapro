import uuid
from datetime import UTC, timedelta

import jwt
import pytest
from django.conf import settings
from django.test import override_settings
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken

from domain.identity.verification import EmailVerificationToken
from infrastructure.identity.jwt_token_service import JWTTokenService


@override_settings(PASSWORD_RESET_TIMEOUT=timedelta(hours=1))
def test_password_reset_token_roundtrip():
    service = JWTTokenService()
    user_id = str(uuid.uuid4())
    token = service.create_password_reset_token(user_id)
    assert service.decode_password_reset_token_payload(token)["user_id"] == user_id
    payload = jwt.decode(token, settings.SECRET_KEY, algorithms=["HS256"])
    assert payload["env"] == settings.TOKEN_ENV
    assert payload["jti"]


def test_invalid_token_returns_none():
    service = JWTTokenService()
    assert service.decode_password_reset_token_payload("garbage") is None


pytestmark = pytest.mark.django_db


@override_settings(
    SECRET_KEY="*5f*tl1v=p0v=(l9f6e)*c7a-bq6mr=sl-!ub3hn42cq0m3br5",
    SIMPLE_JWT={"SIGNING_KEY": "*5f*tl1v=p0v=(l9f6e)*c7a-bq6mr=sl-!ub3hn42cq0m3br5"},
)
def test_wrong_token_type_returns_none():
    service = JWTTokenService()
    token = service.create_access_token("user-123", "planner")
    assert service.decode_password_reset_token_payload(token) is None


def test_access_token_includes_environment_claim():
    service = JWTTokenService()
    token = service.create_access_token("user-123", "planner")
    decoded = AccessToken(token)
    assert decoded["env"] == settings.TOKEN_ENV


def test_access_token_can_carry_step_up_claim():
    service = JWTTokenService()
    regular = AccessToken(service.create_access_token("user-123", "planner"))
    stepped_up = AccessToken(
        service.create_access_token("user-123", "planner", step_up=True)
    )

    assert regular["step_up"] is False
    assert stepped_up["step_up"] is True


def test_issue_step_up_token_carries_step_up_claim_and_short_lifetime():
    from application.identity.shared.dtos import StepUpTokenRequest
    from infrastructure.identity.jwt_token_service import STEP_UP_TOKEN_LIFETIME_SECONDS

    service = JWTTokenService()
    claims = service.inspect_access_token(
        service.create_access_token("user-123", "planner", family_id="family-1"),
        context="test",
    )
    token = service.issue_step_up_token(
        StepUpTokenRequest(claims=claims, jti="step-up-jti")
    )
    decoded = AccessToken(token)

    assert decoded["step_up"] is True
    assert decoded["jti"] == "step-up-jti"
    lifetime_seconds = decoded["exp"] - decoded["iat"]
    assert lifetime_seconds == STEP_UP_TOKEN_LIFETIME_SECONDS


def test_session_tokens_share_family():
    service = JWTTokenService()
    access, refresh = service.create_session_tokens("user-123", "planner")
    access_payload = AccessToken(access)
    refresh_payload = RefreshToken(refresh)

    assert access_payload["family"] == refresh_payload["family"]
    assert access_payload["role"] == "planner"
    assert refresh_payload["role"] == "planner"
    assert access_payload["step_up"] is False
    assert refresh_payload["step_up"] is False
    assert access_payload["env"] == settings.TOKEN_ENV
    assert refresh_payload["env"] == settings.TOKEN_ENV


def test_session_tokens_do_not_embed_profile_bootstrap_claims():
    service = JWTTokenService()
    access, refresh = service.create_session_tokens(
        "user-123",
        "planner",
        bootstrap_claims={
            "email": "test@example.com",
            "first_name": "Test",
            "last_name": "User",
            "display_name": "Test User",
            "avatar": None,
            "is_active": True,
            "is_verified": True,
            "has_password": True,
            "requires_password_setup": False,
            "two_factor_enabled": False,
            "is_authenticated": True,
            "onboarding_complete": True,
            "created_at": "2026-05-28T00:00:00Z",
            "last_login": None,
        },
    )
    access_payload = AccessToken(access)
    refresh_payload = RefreshToken(refresh)
    excluded_claims = {
        "email",
        "first_name",
        "last_name",
        "display_name",
        "avatar",
        "created_at",
        "last_login",
    }

    for claim in excluded_claims:
        assert claim not in access_payload
        assert claim not in refresh_payload
    assert access_payload["user_id"] == "user-123"
    assert access_payload["role"] == "planner"
    assert refresh_payload["role"] == "planner"
    assert access_payload["auth_token_version"] == 0
    assert refresh_payload["auth_token_version"] == 0


@override_settings(TOKEN_ENV="identity-prod", PAYMENT_ENV="payment-live")
def test_password_reset_token_uses_token_env_not_payment_env():
    service = JWTTokenService()
    token = service.create_password_reset_token("user-123")
    payload = jwt.decode(token, settings.SECRET_KEY, algorithms=["HS256"])

    assert payload["env"] == "identity-prod"
    assert payload["env"] != settings.PAYMENT_ENV


@override_settings(TOKEN_ENV="identity-prod", PAYMENT_ENV="payment-live")
def test_payment_env_change_does_not_invalidate_password_reset_token():
    service = JWTTokenService()
    token = service.create_password_reset_token("user-123")

    with override_settings(PAYMENT_ENV="payment-test"):
        assert (
            service.decode_password_reset_token_payload(token)["user_id"] == "user-123"
        )


@override_settings(TOKEN_ENV="identity-prod")
def test_token_env_change_invalidates_password_reset_token():
    service = JWTTokenService()
    token = service.create_password_reset_token("user-123")

    with override_settings(TOKEN_ENV="identity-staging"):
        assert service.decode_password_reset_token_payload(token) is None


@override_settings(TOKEN_ENV="identity-prod", PAYMENT_ENV="payment-live")
def test_email_verification_and_temp_tokens_use_token_env():
    service = JWTTokenService()

    email_token = service.create_email_verification_token("user-123", "challenge-123")
    challenge_id = str(uuid.uuid4())
    user_id = str(uuid.uuid4())
    temp_token = service.create_temp_token(user_id, challenge_id)

    email_payload = jwt.decode(email_token, settings.SECRET_KEY, algorithms=["HS256"])
    temp_payload = jwt.decode(temp_token, settings.SECRET_KEY, algorithms=["HS256"])
    assert email_payload["env"] == "identity-prod"
    assert temp_payload["env"] == "identity-prod"
    assert temp_payload["jti"]
    assert temp_payload["challenge_id"] == challenge_id
    assert (
        service.verify_email_verification_token(EmailVerificationToken(email_token))
        == "challenge-123"
    )
    grant = service.inspect_mfa_login_grant(temp_token)
    assert grant is not None
    assert str(grant.account_id) == user_id
    assert str(grant.challenge_id) == challenge_id
    assert grant.grant_id == temp_payload["jti"]


@override_settings(
    TOKEN_ENV="identity-prod",
    PAYMENT_ENV="legacy-test",
    ACCEPT_LEGACY_PAYMENT_ENV_TOKENS=True,
)
def test_legacy_payment_env_password_reset_token_accepted(caplog):
    now = settings.PASSWORD_RESET_TIMEOUT
    token = jwt.encode(
        {
            "user_id": "user-123",
            "token_type": "password_reset",
            "jti": str(uuid.uuid4()),
            "env": "legacy-test",
            "exp": datetime_utc_plus(now),
            "iat": datetime_utc_plus(timedelta(seconds=0)),
        },
        settings.SECRET_KEY,
        algorithm="HS256",
    )
    caplog.set_level("WARNING", logger="infrastructure.identity.jwt_token_service")

    assert (
        JWTTokenService().decode_password_reset_token_payload(token)["user_id"]
        == "user-123"
    )
    assert "legacy_payment_env_token_accepted_for_identity" in caplog.text


@override_settings(
    TOKEN_ENV="identity-prod",
    PAYMENT_ENV="legacy-test",
    ACCEPT_LEGACY_PAYMENT_ENV_TOKENS=False,
)
def test_legacy_payment_env_password_reset_token_rejected_when_disabled():
    token = jwt.encode(
        {
            "user_id": "user-123",
            "token_type": "password_reset",
            "jti": str(uuid.uuid4()),
            "env": "legacy-test",
            "exp": datetime_utc_plus(settings.PASSWORD_RESET_TIMEOUT),
            "iat": datetime_utc_plus(timedelta(seconds=0)),
        },
        settings.SECRET_KEY,
        algorithm="HS256",
    )

    assert JWTTokenService().decode_password_reset_token_payload(token) is None


@override_settings(TOKEN_ENV="")
def test_missing_token_env_raises_clear_error(caplog):
    caplog.set_level("ERROR", logger="infrastructure.identity.jwt_token_service")

    with pytest.raises(ValueError, match="TOKEN_ENV must be configured"):
        JWTTokenService().create_password_reset_token("user-123")

    assert "identity_token_env_missing" in caplog.text


def datetime_utc_plus(delta):
    from datetime import datetime

    return datetime.now(UTC) + delta
