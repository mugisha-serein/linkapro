import logging
import uuid
from datetime import timedelta
from typing import ClassVar

import pytest
from django.core import mail
from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from application.identity.shared.ports import SESSION_ID_CLAIM
from application.identity.verification.request_email_verification import (
    RequestEmailVerificationResult,
)
from domain.identity.account import User, UserRole
from domain.identity.credentials import Email, PasswordHash, PlainPassword
from domain.identity.mfa import MfaMethod, MfaPolicy, TOTPSecret
from domain.identity.verification import (
    EmailVerificationToken,
    VerificationCode,
    VerificationPolicy,
    VerificationPurpose,
)
from infrastructure.identity.django_authentication_attempt_repository import (
    DjangoAuthenticationAttemptRepository,
)
from infrastructure.identity.django_mfa_challenge_store import (
    DjangoMfaChallengeRepository,
)
from infrastructure.identity.django_user_repository import DjangoUserRepository
from infrastructure.identity.django_verification_challenge_repository import (
    DjangoVerificationChallengeRepository,
    verification_code_hmac_key,
)
from infrastructure.identity.jwt_token_service import (
    JWTTokenService,
    password_reset_token_hash,
)
from infrastructure.identity.shared.security_primitives import DjangoPasswordHasher
from interface.identity.models import (
    IdentityDomainEventOutbox,
    IdentitySession,
    PasswordHistoryEntry,
    PasswordResetEmailDelivery,
    PasswordResetToken,
)
from interface.identity.models import (
    User as DjangoUser,
)
from interface.identity.password_reset_email import send_password_reset_email
from interface.identity.throttles import clear_login_failures
from tasks.email_tasks import send_password_reset_email_task
from tasks.identity_domain_events import publish_identity_domain_event

pytestmark = pytest.mark.django_db(transaction=True)

GENERIC_FORGOT_PASSWORD_DETAIL = (
    "If an account exists for that email, password reset instructions have been sent."
)
FORGOT_PASSWORD_SUCCESS_RESPONSE = {
    "success": True,
    "code": "password_reset_email_queued",
    "message": GENERIC_FORGOT_PASSWORD_DETAIL,
    "data": {},
    "detail": GENERIC_FORGOT_PASSWORD_DETAIL,
}
PASSWORD_RESET_TOKEN_INVALID_RESPONSE = {
    "success": False,
    "code": "password_reset_token_invalid",
    "message": "This reset link has expired or is invalid.",
    "field_errors": {"token": ["Invalid or expired reset token."]},
}
COOKIE_AUTH_ORIGIN = "http://localhost:3000"


class _KeyProvider:
    """Stateless stand-in for the Vault-backed envelope key provider."""

    _PREFIX = b"wrapped:"

    def wrap_dek(self, dek):
        return self._PREFIX + dek

    def unwrap_dek(self, wrapped):
        return wrapped[len(self._PREFIX) :]


def _auth_throttle_rates(**overrides):
    rates = {
        "login_ip": "100/min",
        "login_email": "100/min",
        "register_ip": "100/hour",
        "register_email_domain": "100/hour",
        "two_factor_ip": "100/min",
        "two_factor_temp_token": "100/min",
    }
    rates.update(overrides)
    return {"DEFAULT_THROTTLE_RATES": rates}


def _create_delivery(user: DjangoUser, status=PasswordResetEmailDelivery.Status.QUEUED):
    return PasswordResetEmailDelivery.objects.create(
        user=user,
        email_hash="a" * 64,
        email_domain=user.email.rsplit("@", 1)[1],
        status=status,
        provider="locmem",
    )


def _issue_reset_token(user: DjangoUser) -> str:
    return JWTTokenService().issue_password_reset_token(user)


class TestIdentityViews:
    @pytest.fixture(autouse=True)
    def setup(self, monkeypatch):
        class InMemoryTokenBlacklist:
            blacklisted: ClassVar[set[str]] = set()
            blacklisted_families: ClassVar[set[str]] = set()

            def is_blacklisted(self, jti):
                return jti in self.blacklisted

            def blacklist(self, jti, ttl):
                self.blacklisted.add(jti)

            def is_family_blacklisted(self, family_id):
                return family_id in self.blacklisted_families

            def blacklist_family(self, family_id):
                self.blacklisted_families.add(family_id)

            def is_mfa_grant_blacklisted(self, grant):
                return self.is_blacklisted(grant.grant_id)

            def blacklist_mfa_grant(self, grant):
                self.blacklist(
                    grant.grant_id, grant.remaining_ttl_seconds(now=timezone.now())
                )

        def django_user_repository_factory():
            return DjangoUserRepository(key_provider=_KeyProvider())

        monkeypatch.setattr(
            "interface.identity.services.RedisTokenBlacklist", InMemoryTokenBlacklist
        )
        monkeypatch.setattr(
            "infrastructure.identity.hardened_jwt_authentication.RedisTokenBlacklist",
            InMemoryTokenBlacklist,
        )
        monkeypatch.setattr(
            "interface.identity.services.DjangoUserRepository",
            django_user_repository_factory,
        )
        cache.clear()
        self.repo = DjangoUserRepository(key_provider=_KeyProvider())
        self.hasher = DjangoPasswordHasher()
        self.client = APIClient()

    def test_login_without_trailing_slash_does_not_raise_append_slash_error(self):
        # Regression test: POST /login (without trailing slash) must be handled
        # by the optional-slash URL pattern instead of triggering Django's
        # APPEND_SLASH redirect, which raises a RuntimeError/500 for POST bodies.
        url = reverse("login")
        assert url.endswith("/login")
        response = self.client.post(
            url,
            {"email": "unknown-noslash@example.com", "password": "WrongPass1!"},
            format="json",
        )
        # Should be a normal controlled response (unknown user -> 401), not a 500.
        assert response.status_code == 401
        assert response.data["success"] is False

    def test_register_without_trailing_slash_does_not_raise_append_slash_error(self):
        url = reverse("register")
        assert url.endswith("/register")
        data = {
            "email": "noslash-register@example.com",
            "password": "StrongPass1!",
            "first_name": "No",
            "last_name": "Slash",
            "role": "planner",
        }
        response = self.client.post(url, data, format="json")
        assert response.status_code == 201
        assert response.data["success"] is True
        assert response.data["code"] == "registration_completed"

        user = self.repo.get_by_email(Email("noslash-register@example.com"))
        assert user is not None

    def test_post_endpoints_accept_with_and_without_trailing_slash(self):
        # Every identity POST endpoint is registered once with an optional
        # trailing slash. Both forms must behave identically and never surface
        # Django's APPEND_SLASH RuntimeError/500 for POST bodies.
        probes = [
            ("forgot-password", {"email": "not-an-email"}, {}),
            (
                "reset-password",
                {"token": "bad-token", "new_password": "ValidPass2024!"},
                {},
            ),
            ("2fa-login", {"temp_token": "bad-temp-token", "token": "000000"}, {}),
            ("step-up", {"password": "Whatever2024!"}, {}),
            (
                "change-password",
                {"current_password": "Whatever2024!", "new_password": "Whatever2024!"},
                {},
            ),
            ("2fa-disable", {}, {}),
            ("setup-password", {"password": "Whatever2024!"}, {}),
            ("request-email-verification", {}, {}),
            ("revoke", {}, {}),
            # Dynamic-segment POST routes: the optional-slash re_path patterns
            # pass string kwargs (no typed converters), so these exercise both
            # the slash handling and the views' uuid coercion.
            ("assign-role", {"new_role": "vendor"}, {"user_id": uuid.uuid4()}),
            (
                "restore-account",
                {"reason": "suspension lifted"},
                {"user_id": uuid.uuid4()},
            ),
            ("revoke-named-session", {}, {"session_id": uuid.uuid4()}),
            ("resend-email-verification", {}, {"challenge_id": uuid.uuid4()}),
        ]
        for name, payload, url_kwargs in probes:
            plain_url = reverse(name, kwargs=url_kwargs)
            slash_url = plain_url + "/"
            assert not plain_url.endswith("/")
            plain_status = self.client.post(
                plain_url, payload, format="json"
            ).status_code
            slash_status = self.client.post(
                slash_url, payload, format="json"
            ).status_code
            assert plain_status == slash_status, (name, plain_status, slash_status)
            assert plain_status < 500, (name, plain_status)

    def test_get_endpoints_accept_with_and_without_trailing_slash(self):
        for name in ("profile", "users-me", "active-sessions"):
            plain_url = reverse(name)
            slash_url = plain_url + "/"
            assert not plain_url.endswith("/")
            plain_status = self.client.get(plain_url).status_code
            slash_status = self.client.get(slash_url).status_code
            assert plain_status == slash_status, (name, plain_status, slash_status)
            assert plain_status < 500, (name, plain_status)

    def test_register_success(self):
        url = reverse("register")
        data = {
            "email": "new@example.com",
            "password": "StrongPass1!",
            "first_name": "Test",
            "last_name": "User",
            "role": "planner",
        }
        response = self.client.post(url, data, format="json")
        assert response.status_code == 201
        assert response.data["success"] is True
        assert response.data["code"] == "registration_completed"
        assert response.data["data"]["user"]["email"] == "new@example.com"

        user = self.repo.get_by_email(Email("new@example.com"))
        assert user is not None

    def test_register_duplicate_email(self):
        plain = PlainPassword("StrongPass1!")
        hashed = self.hasher.hash(plain)
        user = User(
            id=uuid.uuid4(),
            email=Email("exists@example.com"),
            password_hash=PasswordHash(hashed),
            first_name="A",
            last_name="B",
            role=UserRole.PLANNER,
        )
        self.repo.save(user)

        url = reverse("register")
        data = {
            "email": "exists@example.com",
            "password": "StrongPass1!",
            "first_name": "Test",
            "last_name": "User",
            "role": "planner",
        }
        response = self.client.post(url, data, format="json")
        assert response.status_code == 400
        assert response.data["success"] is False
        assert response.data["code"] == "registration_validation_failed"
        assert "email" in response.data["field_errors"]

    def test_register_then_login_success(self):
        register_url = reverse("register")
        login_url = reverse("login")

        register_response = self.client.post(
            register_url,
            {
                "email": "fresh@example.com",
                "password": "StrongPass1!",
                "first_name": "Fresh",
                "last_name": "User",
                "role": "planner",
            },
            format="json",
        )
        assert register_response.status_code == 201
        # The repository treats the status column as authoritative, so flipping
        # only the legacy is_verified flag would leave the account stuck in
        # pending_verification (login denied as account_inactive). Mirror what
        # mark_verified() does: update the status alongside the flag.
        DjangoUser.objects.filter(email="fresh@example.com").update(
            is_verified=True, status="active"
        )

        login_response = self.client.post(
            login_url,
            {
                "email": "fresh@example.com",
                "password": "StrongPass1!",
            },
            format="json",
        )
        assert login_response.status_code == 200
        assert login_response.data["success"] is True
        assert login_response.data["code"] == "login_completed"
        assert "access" in login_response.data["data"]
        assert "refresh_token" not in login_response.data
        assert "user" in login_response.data["data"]
        assert login_response.data["data"]["user"]["display_name"] == "Fresh User"
        assert login_response.data["data"]["user"]["requires_password_setup"] is False
        assert "refresh_token" in login_response.cookies
        assert login_response.cookies["refresh_token"]["httponly"] is True
        assert login_response.cookies["refresh_token"]["path"] == "/"

    def test_login_success(self):
        plain = PlainPassword("StrongPass1!")
        hashed = self.hasher.hash(plain)
        user = User(
            id=uuid.uuid4(),
            email=Email("login@example.com"),
            password_hash=PasswordHash(hashed),
            first_name="L",
            last_name="User",
            role=UserRole.PLANNER,
            is_active=True,
            is_verified=True,
        )
        self.repo.save(user)

    def test_login_wrong_password(self, caplog):
        plain = PlainPassword("Correct1!")
        hashed = self.hasher.hash(plain)

        # Sanity check: hasher works as expected
        assert (
            self.hasher.verify(PlainPassword("Correct1!"), PasswordHash(hashed)) is True
        )
        assert (
            self.hasher.verify(PlainPassword("WrongPass1!"), PasswordHash(hashed))
            is False
        )

        user = User(
            id=uuid.uuid4(),
            email=Email("wrong-login@example.com"),
            password_hash=PasswordHash(hashed),
            first_name="W",
            last_name="User",
            role=UserRole.PLANNER,
            is_verified=True,
        )
        self.repo.save(user)

        url = reverse("login")
        data = {"email": "wrong-login@example.com", "password": "WrongPass1!"}
        with caplog.at_level(logging.INFO):
            response = self.client.post(url, data, format="json")
        assert response.status_code == 401
        assert response.data["success"] is False
        assert response.data["code"] == "invalid_credentials"
        assert "error" not in response.data
        assert any(record.message == "password_mismatch" for record in caplog.records)
        assert not any(
            record.message == "identity_authentication_failed"
            for record in caplog.records
        )

    def test_login_unknown_user_logs_user_not_found(self, caplog):
        with caplog.at_level(logging.INFO):
            response = self.client.post(
                reverse("login"),
                {"email": "missing-login@example.com", "password": "WrongPass1!"},
                format="json",
            )

        assert response.status_code == 401
        assert response.data["code"] == "invalid_credentials"
        assert any(record.message == "user_not_found" for record in caplog.records)
        assert not any(
            record.message == "identity_authentication_failed"
            for record in caplog.records
        )

    def test_login_locked_account_returns_account_locked(self):
        # An account locked via its status (admin/automated lock) surfaces as
        # 423 account_locked through the unified eligibility policy, not a
        # generic 401. The message is neutral (covers the lockout case too).
        DjangoUser.objects.create_user(
            email="locked-login@example.com",
            password="StrongPass1!",
            first_name="Locked",
            last_name="Login",
            role="planner",
            is_active=False,
            is_verified=True,
            status="locked",
        )

        response = self.client.post(
            reverse("login"),
            {"email": "locked-login@example.com", "password": "StrongPass1!"},
            format="json",
        )

        assert response.status_code == 423
        assert response.data["success"] is False
        assert response.data["code"] == "account_locked"
        assert response.data["message"] == "Account is locked. Please try again later."

    def test_login_unverified_account_returns_email_verification_required(self, caplog):
        # An unverified account with the CORRECT password surfaces the distinct
        # code so the login page can route to the verify/resend screen.
        DjangoUser.objects.create_user(
            email="unverified-login@example.com",
            password="StrongPass1!",
            first_name="Unverified",
            last_name="Login",
            role="planner",
            is_active=True,
            is_verified=False,
            status="pending_verification",
        )

        with caplog.at_level(logging.INFO):
            response = self.client.post(
                reverse("login"),
                {"email": "unverified-login@example.com", "password": "StrongPass1!"},
                format="json",
            )

        assert response.status_code == 401
        assert response.data["success"] is False
        assert response.data["code"] == "email_verification_required"
        assert (
            response.data["message"] == "Please verify your email address to sign in."
        )
        assert any(
            record.message == "email_verification_required" for record in caplog.records
        )

    def test_login_unverified_account_wrong_password_is_generic(self, caplog):
        # Anti-enumeration: without the correct password the unverified state is
        # never revealed — the response stays a generic credentials failure.
        DjangoUser.objects.create_user(
            email="unverified-wrong@example.com",
            password="StrongPass1!",
            first_name="Unverified",
            last_name="Wrong",
            role="planner",
            is_active=True,
            is_verified=False,
            status="pending_verification",
        )

        with caplog.at_level(logging.INFO):
            response = self.client.post(
                reverse("login"),
                {"email": "unverified-wrong@example.com", "password": "WrongPass1!"},
                format="json",
            )

        assert response.status_code == 401
        assert response.data["code"] == "invalid_credentials"
        assert response.data["message"] == "Invalid email or password."
        assert any(record.message == "password_mismatch" for record in caplog.records)
        assert not any(
            record.message == "email_verification_required" for record in caplog.records
        )

    def test_login_suspended_account_returns_generic_invalid_credentials(self):
        DjangoUser.objects.create_user(
            email="suspended-login@example.com",
            password="StrongPass1!",
            first_name="Suspended",
            last_name="Login",
            role="planner",
            is_active=False,
            is_verified=True,
            status="suspended",
        )

        response = self.client.post(
            reverse("login"),
            {"email": "suspended-login@example.com", "password": "StrongPass1!"},
            format="json",
        )

        assert response.status_code == 401
        assert response.data["success"] is False
        assert response.data["code"] == "invalid_credentials"

    @pytest.mark.parametrize("role", ["admin", "vendor", "planner"])
    @override_settings(COOKIE_AUTH_ALLOWED_ORIGINS=[COOKIE_AUTH_ORIGIN])
    def test_active_verified_roles_login_and_refresh(self, role):
        user = DjangoUser.objects.create_user(
            email=f"{role}@example.com",
            password="StrongPass1!",
            first_name=role.title(),
            last_name="User",
            role=role,
            is_active=True,
            is_verified=True,
            is_staff=(role == "admin"),
        )

        login_response = self.client.post(
            reverse("login"),
            {"email": f"{role}@example.com", "password": "StrongPass1!"},
            format="json",
        )

        assert login_response.status_code == 200
        assert login_response.data["code"] == "login_completed"
        assert login_response.data["data"]["user"]["id"] == str(user.id)
        assert login_response.data["data"]["user"]["role"] == role
        assert "access" in login_response.data["data"]
        assert "refresh_token" in login_response.cookies
        refresh_cookie = login_response.cookies["refresh_token"]
        assert refresh_cookie["httponly"] is True
        assert refresh_cookie["path"] == "/"
        assert refresh_cookie["samesite"] == "None"
        assert refresh_cookie["secure"] is True
        assert refresh_cookie["domain"] == ""

        access_token = login_response.data["data"]["access"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access_token}")
        profile_response = self.client.get(reverse("profile"), format="json")
        assert profile_response.status_code == 200
        assert profile_response.data["code"] == "profile_loaded"

        self.client.credentials()
        self.client.cookies["refresh_token"] = refresh_cookie.value
        refresh_response = self.client.post(
            reverse("refresh"), format="json", HTTP_ORIGIN=COOKIE_AUTH_ORIGIN
        )
        assert refresh_response.status_code == 200
        assert refresh_response.data["code"] == "token_refreshed"
        assert "access" in refresh_response.data["data"]
        assert refresh_response.data["data"]["user"]["role"] == role
        assert "refresh_token" in refresh_response.cookies

    @override_settings(COOKIE_AUTH_ALLOWED_ORIGINS=[COOKIE_AUTH_ORIGIN])
    def test_vendor_login_resolves_existing_mixed_case_email(self):
        user = DjangoUser.objects.create_user(
            email="Vendor.Mixed@example.com",
            password="StrongPass1!",
            first_name="Vendor",
            last_name="Mixed",
            role="vendor",
            is_active=True,
            is_verified=True,
        )

        response = self.client.post(
            reverse("login"),
            {"email": "vendor.mixed@example.com", "password": "StrongPass1!"},
            format="json",
        )

        assert response.status_code == 200
        assert response.data["code"] == "login_completed"
        assert response.data["data"]["user"]["id"] == str(user.id)
        assert response.data["data"]["user"]["role"] == "vendor"
        assert "refresh_token" in response.cookies

    def test_login_uses_login_rate_limit_checked_event(self, caplog):
        DjangoUser.objects.create_user(
            email="throttle-login@example.com",
            password="StrongPass1!",
            first_name="Throttle",
            last_name="Login",
            role="planner",
            is_active=True,
            is_verified=True,
        )

        with caplog.at_level(logging.INFO):
            response = self.client.post(
                reverse("login"),
                {"email": "throttle-login@example.com", "password": "StrongPass1!"},
                format="json",
            )

        assert response.status_code == 200
        checked_events = [
            record
            for record in caplog.records
            if record.message == "login_rate_limit_checked"
        ]
        assert len(checked_events) == 2
        assert {record.scope for record in checked_events} == {
            "login_ip",
            "login_email",
        }
        assert not any(
            record.message == "password_recovery_rate_limit_checked"
            for record in caplog.records
        )

    @override_settings(REST_FRAMEWORK=_auth_throttle_rates(login_ip="2/min"))
    def test_login_ip_throttle_blocks_after_configured_limit(self):
        for index in range(2):
            response = self.client.post(
                reverse("login"),
                {
                    "email": f"ip-throttle-{index}@example.com",
                    "password": "WrongPass1!",
                },
                format="json",
                REMOTE_ADDR="203.0.113.10",
            )
            assert response.status_code == 401

        response = self.client.post(
            reverse("login"),
            {"email": "ip-throttle-final@example.com", "password": "WrongPass1!"},
            format="json",
            REMOTE_ADDR="203.0.113.10",
        )

        assert response.status_code == 429
        assert response.data["success"] is False
        assert response.data["code"] == "login_rate_limited"
        assert (
            response.data["message"]
            == "Too many sign-in attempts. Please try again later."
        )
        assert response.data["field_errors"] == {}

    @override_settings(
        REST_FRAMEWORK=_auth_throttle_rates(login_ip="100/min", login_email="2/min"),
        LOGIN_FAILURE_LOCKOUT_THRESHOLD=8,
    )
    def test_login_email_throttle_blocks_repeated_email_across_ips(self):
        for index in range(2):
            response = self.client.post(
                reverse("login"),
                {"email": "email-throttle@example.com", "password": "WrongPass1!"},
                format="json",
                REMOTE_ADDR=f"203.0.113.{index + 20}",
            )
            assert response.status_code == 401

        response = self.client.post(
            reverse("login"),
            {"email": "email-throttle@example.com", "password": "WrongPass1!"},
            format="json",
            REMOTE_ADDR="203.0.113.30",
        )

        assert response.status_code == 429
        assert response.data["code"] == "login_rate_limited"

    @override_settings(
        REST_FRAMEWORK=_auth_throttle_rates(login_ip="100/min"),
        LOGIN_FAILURE_LOCKOUT_THRESHOLD=8,
    )
    def test_login_user_identifier_is_not_http_throttled_across_ips(self):
        for index in range(3):
            response = self.client.post(
                reverse("login"),
                {"email": "user-throttle@example.com", "password": "WrongPass1!"},
                format="json",
                REMOTE_ADDR=f"203.0.113.{index + 40}",
            )
            assert response.status_code == 401

        response = self.client.post(
            reverse("login"),
            {"email": "user-throttle@example.com", "password": "WrongPass1!"},
            format="json",
            REMOTE_ADDR="203.0.113.50",
        )

        assert response.status_code == 401
        assert response.data["code"] == "invalid_credentials"

    @override_settings(
        LOGIN_FAILURE_LOCKOUT_THRESHOLD=2, LOGIN_FAILURE_LOCKOUT_SECONDS=900
    )
    def test_failed_login_increments_progressive_counter_and_locks_out(self):
        first = self.client.post(
            reverse("login"),
            {"email": "progressive@example.com", "password": "WrongPass1!"},
            format="json",
        )
        second = self.client.post(
            reverse("login"),
            {"email": "progressive@example.com", "password": "WrongPass1!"},
            format="json",
        )

        response = self.client.post(
            reverse("login"),
            {"email": "progressive@example.com", "password": "WrongPass1!"},
            format="json",
        )

        assert first.status_code == 401
        assert second.status_code == 423
        assert second.data["code"] == "account_locked"
        assert response.status_code == 423
        assert response.data["code"] == "account_locked"

    @override_settings(
        REST_FRAMEWORK=_auth_throttle_rates(login_ip="100/min"),
        LOGIN_FAILURE_LOCKOUT_THRESHOLD=2,
        LOGIN_FAILURE_LOCKOUT_SECONDS=60,
        LOGIN_FAILURE_OBSERVATION_WINDOW_SECONDS=60,
    )
    def test_failed_login_lockout_persists_and_expires_naturally(self, monkeypatch):
        user = DjangoUser.objects.create_user(
            email="lock-expiry@example.com",
            password="StrongPass1!",
            first_name="Lock",
            last_name="Expiry",
            role="planner",
            is_verified=True,
        )
        current_time = {"value": timezone.now()}

        class FrozenSystemClock:
            def now(self):
                return current_time["value"]

        monkeypatch.setattr(
            "application.identity.account_lockout.SystemClock", FrozenSystemClock
        )

        first = self.client.post(
            reverse("login"),
            {"email": "lock-expiry@example.com", "password": "WrongPass1!"},
            format="json",
        )
        second = self.client.post(
            reverse("login"),
            {"email": "lock-expiry@example.com", "password": "WrongPass1!"},
            format="json",
        )

        attempt_repository = DjangoAuthenticationAttemptRepository()
        persisted_counter = attempt_repository.load_failed_attempt_counter(
            "lock-expiry@example.com"
        )
        assert first.status_code == 401
        assert second.status_code == 423
        assert second.data["code"] == "account_locked"
        assert persisted_counter.locked_until == current_time["value"] + timedelta(
            seconds=60
        )

        still_locked = self.client.post(
            reverse("login"),
            {"email": "lock-expiry@example.com", "password": "StrongPass1!"},
            format="json",
        )

        assert still_locked.status_code == 423
        assert still_locked.data["code"] == "account_locked"

        current_time["value"] = current_time["value"] + timedelta(seconds=61)
        unlocked = self.client.post(
            reverse("login"),
            {"email": "lock-expiry@example.com", "password": "StrongPass1!"},
            format="json",
        )

        assert unlocked.status_code == 200
        assert unlocked.data["code"] == "login_completed"
        assert attempt_repository.load_failed_attempt_counter(user.email).attempts == ()
        assert (
            attempt_repository.load_failed_attempt_counter(user.email).locked_until
            is None
        )

    @override_settings(
        LOGIN_FAILURE_LOCKOUT_THRESHOLD=8, LOGIN_FAILURE_LOCKOUT_SECONDS=900
    )
    def test_successful_login_clears_progressive_failure_counter(self):
        user = DjangoUser.objects.create_user(
            email="clear-failure@example.com",
            password="StrongPass1!",
            first_name="Clear",
            last_name="Failure",
            role="planner",
            is_verified=True,
        )
        self.client.post(
            reverse("login"),
            {"email": "clear-failure@example.com", "password": "WrongPass1!"},
            format="json",
        )

        attempt_repository = DjangoAuthenticationAttemptRepository()
        assert (
            len(
                attempt_repository.load_failed_attempt_counter(
                    "clear-failure@example.com"
                ).attempts
            )
            == 1
        )

        response = self.client.post(
            reverse("login"),
            {"email": "clear-failure@example.com", "password": "StrongPass1!"},
            format="json",
        )

        assert response.status_code == 200
        assert response.data["code"] == "login_completed"
        assert (
            attempt_repository.load_failed_attempt_counter(
                "clear-failure@example.com"
            ).attempts
            == ()
        )
        assert user.id

    @override_settings(
        LOGIN_FAILURE_LOCKOUT_THRESHOLD=2, LOGIN_FAILURE_LOCKOUT_SECONDS=900
    )
    def test_clear_login_failures_clears_counter_and_lock_recorded_by_use_case(self):
        # Regression for #7 (lockout key mismatch): the login use case records
        # failures keyed by the raw email, but the view-level clear helper used
        # to pass a pre-hashed email fingerprint. The repository hashes the
        # account key again, so the helper cleared a different cache key and the
        # failure counter (and lock) survived successful logins.
        user = DjangoUser.objects.create_user(
            email="key-mismatch@example.com",
            password="StrongPass1!",
            first_name="Key",
            last_name="Mismatch",
            role="planner",
            is_verified=True,
        )
        login_url = reverse("login")
        first = self.client.post(
            login_url,
            {"email": user.email, "password": "WrongPass1!"},
            format="json",
        )
        second = self.client.post(
            login_url,
            {"email": user.email, "password": "WrongPass1!"},
            format="json",
        )

        attempt_repository = DjangoAuthenticationAttemptRepository()
        locked = attempt_repository.load_failed_attempt_counter(user.email)
        assert first.status_code == 401
        assert second.status_code == 423
        assert len(locked.attempts) == 2
        assert locked.locked_until is not None

        # The login view invokes this helper on every successful login.
        clear_login_failures(second.wsgi_request, user.email)

        cleared = attempt_repository.load_failed_attempt_counter(user.email)
        assert cleared.attempts == ()
        assert cleared.locked_until is None

    def test_login_rate_limiter_cache_failure_fails_closed(self, monkeypatch):
        def unavailable(*args, **kwargs):
            raise RuntimeError("cache down")

        monkeypatch.setattr("interface.identity.throttles.cache.get", unavailable)

        response = self.client.post(
            reverse("login"),
            {"email": "cache-failure@example.com", "password": "WrongPass1!"},
            format="json",
        )

        assert response.status_code == 429
        assert response.data["code"] == "login_rate_limited"

    def test_login_failure_logs_do_not_include_raw_secrets(self, caplog):
        caplog.set_level(logging.INFO, logger="interface.identity.throttles")

        response = self.client.post(
            reverse("login"),
            {"email": "secret-log@example.com", "password": "DoNotLogPass1"},
            format="json",
        )

        assert response.status_code == 401
        assert "secret-log@example.com" not in caplog.text
        assert "DoNotLogPass1" not in caplog.text

    def test_login_mfa_required_uses_standard_contract(self):
        user = DjangoUser.objects.create_user(
            email="mfa-required@example.com",
            password="StrongPass1!",
            first_name="Mfa",
            last_name="Required",
            role="planner",
            is_verified=True,
        )
        self.repo.set_totp_secret(user.id, TOTPSecret("JBSWY3DPEHPK3PXP"))

        response = self.client.post(
            reverse("login"),
            {"email": "mfa-required@example.com", "password": "StrongPass1!"},
            format="json",
        )

        assert response.status_code == 200
        assert response.data["success"] is True
        assert response.data["code"] == "mfa_required"
        assert response.data["data"]["requires_2fa"] is True
        # The temp token must only travel via the HttpOnly cookie, never in the
        # JSON response body (XSS-safe channel for the 2FA challenge).
        assert "temp_token" not in response.data["data"]
        assert response.cookies["mfa_temp_token"].value
        assert response.cookies["mfa_temp_token"]["httponly"] is True

    def test_login_mfa_required_without_temp_token_fails_closed(
        self, monkeypatch, caplog
    ):
        from application.identity.authentication import (
            AuthenticationDecision,
            AuthenticationStatus,
        )

        user = DjangoUser.objects.create_user(
            email="mfa-guard@example.com",
            password="StrongPass1!",
            first_name="Mfa",
            last_name="Guard",
            role="planner",
            is_verified=True,
        )

        class _LoginHandlersStub:
            def login_user(self, cmd):
                return AuthenticationDecision(
                    AuthenticationStatus.MFA_REQUIRED, user=user
                )

        monkeypatch.setattr(
            "interface.identity.views.auth.get_command_handlers",
            _LoginHandlersStub,
        )

        with caplog.at_level(logging.ERROR):
            response = self.client.post(
                reverse("login"),
                {"email": "mfa-guard@example.com", "password": "StrongPass1!"},
                format="json",
            )

        assert response.status_code == 500
        assert response.data["success"] is False
        assert response.data["code"] == "mfa_challenge_failed"
        assert "mfa_temp_token" not in response.cookies

        records = [
            r for r in caplog.records if r.message == "mfa_required_without_temp_token"
        ]
        assert len(records) == 1
        record = records[0]
        assert record.client_ip_hash
        assert record.email_hash and record.email_hash != "mfa-guard@example.com"
        assert record.email_domain == "example.com"
        assert record.user_id == str(user.id)
        assert "mfa-guard@example.com" not in caplog.text
        assert "StrongPass1!" not in caplog.text

    def test_login_two_factor_invalid_code_uses_standard_contract(self):
        user = DjangoUser.objects.create_user(
            email="mfa-invalid@example.com",
            password="StrongPass1!",
            first_name="Mfa",
            last_name="Invalid",
            role="planner",
            is_verified=True,
        )
        self.repo.set_totp_secret(user.id, TOTPSecret("JBSWY3DPEHPK3PXP"))
        challenge = MfaPolicy().issue_challenge(
            user_id=user.id,
            method=MfaMethod.TOTP,
            now=timezone.now(),
        )
        DjangoMfaChallengeRepository().save(challenge)
        temp_token = JWTTokenService().create_temp_token(
            str(user.id), str(challenge.id)
        )

        response = self.client.post(
            reverse("2fa-login"),
            {"temp_token": temp_token, "token": "000000"},
            format="json",
        )

        assert response.status_code == 401
        assert response.data["success"] is False
        assert response.data["code"] == "invalid_mfa_code"
        assert response.data["field_errors"]["token"] == ["Invalid verification code."]

    @override_settings(REST_FRAMEWORK=_auth_throttle_rates(two_factor_ip="1/min"))
    def test_two_factor_ip_throttle_blocks_repeated_attempts(self):
        response = self.client.post(
            reverse("2fa-login"),
            {"temp_token": "bad-temp-token-a", "token": "000000"},
            format="json",
            REMOTE_ADDR="198.51.100.10",
        )
        assert response.status_code == 401

        response = self.client.post(
            reverse("2fa-login"),
            {"temp_token": "bad-temp-token-b", "token": "000000"},
            format="json",
            REMOTE_ADDR="198.51.100.10",
        )

        assert response.status_code == 429
        assert response.data["code"] == "mfa_rate_limited"

    @override_settings(
        REST_FRAMEWORK=_auth_throttle_rates(two_factor_temp_token="1/min")
    )
    def test_two_factor_temp_token_throttle_blocks_repeated_token_attempts(self):
        response = self.client.post(
            reverse("2fa-login"),
            {"temp_token": "same-bad-temp-token", "token": "000000"},
            format="json",
            REMOTE_ADDR="198.51.100.20",
        )
        assert response.status_code == 401

        response = self.client.post(
            reverse("2fa-login"),
            {"temp_token": "same-bad-temp-token", "token": "000000"},
            format="json",
            REMOTE_ADDR="198.51.100.21",
        )

        assert response.status_code == 429
        assert response.data["code"] == "mfa_rate_limited"

    @override_settings(MFA_FAILURE_LOCKOUT_THRESHOLD=2, MFA_FAILURE_LOCKOUT_SECONDS=900)
    def test_two_factor_progressive_lockout_blocks_after_failures(self):
        for _ in range(2):
            response = self.client.post(
                reverse("2fa-login"),
                {"temp_token": "progressive-bad-token", "token": "000000"},
                format="json",
            )
            assert response.status_code == 401

        response = self.client.post(
            reverse("2fa-login"),
            {"temp_token": "progressive-bad-token", "token": "000000"},
            format="json",
        )

        assert response.status_code == 429
        assert response.data["code"] == "mfa_rate_limited"

    def test_profile_endpoint_returns_authenticated_user(self):
        user = DjangoUser.objects.create_user(
            email="profile@example.com",
            password="StrongPass1!",
            first_name="Profile",
            last_name="User",
            role="planner",
        )
        self.client.force_authenticate(user=user)

        response = self.client.get(reverse("profile"))
        assert response.status_code == 200
        assert response.data["success"] is True
        assert response.data["code"] == "profile_loaded"
        assert response.data["data"]["user"]["email"] == "profile@example.com"
        assert response.data["data"]["user"]["role"] == "planner"
        assert response.data["data"]["user"]["requires_password_setup"] is False

    def test_list_active_sessions_returns_authenticated_user_sessions(self):
        user = DjangoUser.objects.create_user(
            email="sessions-list@example.com",
            password="StrongPass1!",
            first_name="Session",
            last_name="List",
            role="planner",
            is_verified=True,
        )
        current = IdentitySession.objects.create(
            user=user, token_family="family-current"
        )
        other = IdentitySession.objects.create(user=user, token_family="family-other")
        self.client.force_authenticate(
            user=user, token={SESSION_ID_CLAIM: str(current.id)}
        )

        response = self.client.get(reverse("active-sessions"))

        assert response.status_code == 200
        assert response.data["code"] == "active_sessions_loaded"
        sessions = response.data["data"]["sessions"]
        assert {session["session_id"] for session in sessions} == {
            str(current.id),
            str(other.id),
        }
        assert (
            next(
                session
                for session in sessions
                if session["session_id"] == str(current.id)
            )["is_current"]
            is True
        )

    def test_revoke_named_session_revokes_only_requested_session(self):
        user = DjangoUser.objects.create_user(
            email="sessions-revoke-one@example.com",
            password="StrongPass1!",
            first_name="Session",
            last_name="Revoke",
            role="planner",
            is_verified=True,
        )
        current = IdentitySession.objects.create(
            user=user, token_family="family-current-one"
        )
        target = IdentitySession.objects.create(
            user=user, token_family="family-target-one"
        )
        self.client.force_authenticate(
            user=user, token={SESSION_ID_CLAIM: str(current.id)}
        )

        response = self.client.post(
            reverse("revoke-named-session", kwargs={"session_id": target.id})
        )

        assert response.status_code == 200
        assert response.data["code"] == "session_revoked"
        assert response.data["data"]["revoked_count"] == 1
        target.refresh_from_db()
        current.refresh_from_db()
        assert target.revoked_at is not None
        assert target.revoked_reason == "session_revoked_by_user"
        assert current.revoked_at is None

    def test_revoke_other_sessions_preserves_current_session(self):
        user = DjangoUser.objects.create_user(
            email="sessions-revoke-other@example.com",
            password="StrongPass1!",
            first_name="Session",
            last_name="Other",
            role="planner",
            is_verified=True,
        )
        current = IdentitySession.objects.create(
            user=user, token_family="family-current-other"
        )
        other = IdentitySession.objects.create(
            user=user, token_family="family-other-one"
        )
        another = IdentitySession.objects.create(
            user=user, token_family="family-other-two"
        )
        self.client.force_authenticate(
            user=user, token={SESSION_ID_CLAIM: str(current.id)}
        )

        response = self.client.post(reverse("revoke-other-sessions"))

        assert response.status_code == 200
        assert response.data["code"] == "other_sessions_revoked"
        assert response.data["data"]["revoked_count"] == 2
        current.refresh_from_db()
        other.refresh_from_db()
        another.refresh_from_db()
        assert current.revoked_at is None
        assert other.revoked_at is not None
        assert another.revoked_at is not None

    def test_session_management_user_throttle_blocks_repeated_authenticated_calls(
        self, monkeypatch
    ):
        cache.clear()
        monkeypatch.setenv("SESSION_MANAGEMENT_USER_RATE", "1/min")
        user = DjangoUser.objects.create_user(
            email="sessions-throttle@example.com",
            password="StrongPass1!",
            first_name="Session",
            last_name="Throttle",
            role="planner",
            is_verified=True,
        )
        current = IdentitySession.objects.create(
            user=user, token_family="family-current-throttle"
        )
        self.client.force_authenticate(
            user=user, token={SESSION_ID_CLAIM: str(current.id)}
        )

        first_response = self.client.get(
            reverse("active-sessions"), REMOTE_ADDR="198.51.100.40"
        )
        second_response = self.client.get(
            reverse("active-sessions"), REMOTE_ADDR="198.51.100.41"
        )

        assert first_response.status_code == 200
        assert second_response.status_code == 429
        assert second_response.data["code"] == "session_management_rate_limited"

    def test_change_password_user_throttle_blocks_repeated_authenticated_calls(
        self, monkeypatch
    ):
        cache.clear()
        monkeypatch.setenv("PASSWORD_CHANGE_USER_RATE", "1/min")
        user = DjangoUser.objects.create_user(
            email="change-password-throttle@example.com",
            password="StrongPass1!",
            first_name="Change",
            last_name="Throttle",
            role="planner",
            is_verified=True,
        )
        self.client.force_authenticate(user=user)

        first_response = self.client.post(
            reverse("change-password"),
            {"current_password": "WrongPass1!", "new_password": "StrongPass2!"},
            format="json",
            REMOTE_ADDR="198.51.100.50",
        )
        second_response = self.client.post(
            reverse("change-password"),
            {"current_password": "WrongPass1!", "new_password": "StrongPass2!"},
            format="json",
            REMOTE_ADDR="198.51.100.51",
        )

        assert first_response.status_code == 400  # invalid current password
        assert second_response.status_code == 429
        assert second_response.data["code"] == "password_change_rate_limited"

    def test_setup_password_user_throttle_blocks_repeated_authenticated_calls(
        self, monkeypatch
    ):
        cache.clear()
        monkeypatch.setenv("PASSWORD_CHANGE_USER_RATE", "1/min")
        user = DjangoUser.objects.create_user(
            email="setup-password-throttle@example.com",
            password=None,
            first_name="Setup",
            last_name="Throttle",
            role="planner",
        )
        self.client.force_authenticate(user=user)

        first_response = self.client.post(
            reverse("setup-password"),
            {"password": "StrongPass1!"},
            format="json",
            REMOTE_ADDR="198.51.100.60",
        )
        second_response = self.client.post(
            reverse("setup-password"),
            {"password": "StrongPass1!"},
            format="json",
            REMOTE_ADDR="198.51.100.61",
        )

        assert first_response.status_code == 200
        assert second_response.status_code == 429
        assert second_response.data["code"] == "password_change_rate_limited"

    def test_profile_update_preserves_password_setup_state(self):
        user = DjangoUser.objects.create_user(
            email="vendor-profile@example.com",
            password="StrongPass1!",
            first_name="Vendor",
            last_name="User",
            role="vendor",
        )
        self.client.force_authenticate(user=user)

        response = self.client.patch(
            reverse("profile"),
            {"first_name": "Updated", "last_name": "Vendor"},
            format="json",
        )

        assert response.status_code == 200
        assert response.data["success"] is True
        assert response.data["code"] == "profile_updated"
        assert response.data["data"]["user"]["first_name"] == "Updated"
        assert response.data["data"]["user"]["requires_password_setup"] is False
        assert response.data["data"]["user"]["has_password"] is True

    def test_setup_password_success_uses_standard_contract(self):
        user = DjangoUser.objects.create_user(
            email="setup-contract@example.com",
            password=None,
            first_name="Setup",
            last_name="Contract",
            role="vendor",
        )
        self.client.force_authenticate(user=user)

        response = self.client.post(
            reverse("setup-password"),
            {"password": "StrongPass1!"},
            format="json",
        )

        assert response.status_code == 200
        assert response.data["success"] is True
        assert response.data["code"] == "password_setup_completed"
        assert response.data["data"]["user"]["email"] == "setup-contract@example.com"
        assert response.data["data"]["requires_password_setup"] is False
        assert response.data["data"]["next_path"] == "/vendor/dashboard"

    @override_settings(REST_FRAMEWORK=_auth_throttle_rates(register_ip="1/hour"))
    def test_register_ip_throttle_blocks_account_spam(self):
        first_response = self.client.post(
            reverse("register"),
            {
                "email": "register-ip-one@example.com",
                "password": "StrongPass1!",
                "first_name": "One",
                "last_name": "User",
                "role": "planner",
            },
            format="json",
            REMOTE_ADDR="192.0.2.10",
        )
        assert first_response.status_code == 201

        response = self.client.post(
            reverse("register"),
            {
                "email": "register-ip-two@example.net",
                "password": "StrongPass1!",
                "first_name": "Two",
                "last_name": "User",
                "role": "planner",
            },
            format="json",
            REMOTE_ADDR="192.0.2.10",
        )

        assert response.status_code == 429
        assert response.data["code"] == "registration_rate_limited"

    @override_settings(
        REST_FRAMEWORK=_auth_throttle_rates(register_email_domain="1/hour")
    )
    def test_register_email_domain_throttle_blocks_domain_bursts(self):
        first_response = self.client.post(
            reverse("register"),
            {
                "email": "domain-one@example.org",
                "password": "StrongPass1!",
                "first_name": "One",
                "last_name": "User",
                "role": "planner",
            },
            format="json",
            REMOTE_ADDR="192.0.2.20",
        )
        assert first_response.status_code == 201

        response = self.client.post(
            reverse("register"),
            {
                "email": "domain-two@example.org",
                "password": "StrongPass1!",
                "first_name": "Two",
                "last_name": "User",
                "role": "planner",
            },
            format="json",
            REMOTE_ADDR="192.0.2.21",
        )

        assert response.status_code == 429
        assert response.data["code"] == "registration_rate_limited"

    @override_settings(COOKIE_AUTH_ALLOWED_ORIGINS=[COOKIE_AUTH_ORIGIN])
    def test_refresh_token_returns_access_token(self):
        user = DjangoUser.objects.create_user(
            email="refresh@example.com",
            password="StrongPass1!",
            first_name="Refresh",
            last_name="User",
            role="planner",
            is_verified=True,
        )
        self.client.force_authenticate(user=user)
        login_response = self.client.post(
            reverse("login"),
            {"email": "refresh@example.com", "password": "StrongPass1!"},
            format="json",
        )
        refresh_token = login_response.cookies["refresh_token"].value

        self.client.credentials()
        response = self.client.post(
            reverse("refresh"),
            {"refresh": refresh_token},
            format="json",
            HTTP_ORIGIN=COOKIE_AUTH_ORIGIN,
        )
        assert response.status_code == 200
        assert response.data["success"] is True
        assert response.data["code"] == "token_refreshed"
        assert "access" in response.data["data"]
        assert "user" in response.data["data"]
        assert "refresh_token" in response.cookies

    @override_settings(COOKIE_AUTH_ALLOWED_ORIGINS=[COOKIE_AUTH_ORIGIN])
    def test_refresh_token_can_use_cookie(self):
        DjangoUser.objects.create_user(
            email="cookie-refresh@example.com",
            password="StrongPass1!",
            first_name="Cookie",
            last_name="Refresh",
            role="planner",
            is_verified=True,
        )
        login_response = self.client.post(
            reverse("login"),
            {"email": "cookie-refresh@example.com", "password": "StrongPass1!"},
            format="json",
        )
        refresh_token = login_response.cookies["refresh_token"].value

        self.client.cookies["refresh_token"] = refresh_token
        response = self.client.post(
            reverse("refresh"), format="json", HTTP_ORIGIN=COOKIE_AUTH_ORIGIN
        )
        assert response.status_code == 200
        assert response.data["success"] is True
        assert response.data["code"] == "token_refreshed"
        assert "access" in response.data["data"]
        assert "user" in response.data["data"]

    @override_settings(COOKIE_AUTH_ALLOWED_ORIGINS=[COOKIE_AUTH_ORIGIN])
    def test_revoke_token_clears_cookies(self):
        DjangoUser.objects.create_user(
            email="revoke@example.com",
            password="StrongPass1!",
            first_name="Revoke",
            last_name="User",
            role="planner",
            is_verified=True,
        )
        login_response = self.client.post(
            reverse("login"),
            {"email": "revoke@example.com", "password": "StrongPass1!"},
            format="json",
        )
        refresh_token = login_response.cookies["refresh_token"].value

        response = self.client.post(
            reverse("revoke"),
            {"refresh": refresh_token},
            format="json",
            HTTP_ORIGIN=COOKIE_AUTH_ORIGIN,
        )
        assert response.status_code == 200
        assert response.data["success"] is True
        assert response.data["code"] == "session_revoked"
        assert response.data["data"] == {}
        assert "access_token" in response.cookies
        assert response.cookies["access_token"].value == ""
        assert response.cookies["access_token"]["max-age"] == 0
        assert "refresh_token" in response.cookies
        assert response.cookies["refresh_token"].value == ""
        assert response.cookies["refresh_token"]["max-age"] == 0

    @override_settings(
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
        DEFAULT_FROM_EMAIL="no-reply@example.test",
        FRONTEND_URL="https://app.example.test",
    )
    def test_forgot_password_existing_active_user_enqueues_email(self, monkeypatch):
        mail.outbox = []
        enqueued = {}
        DjangoUser.objects.create_user(
            email="reset@example.com",
            password="StrongPass1!",
            first_name="Reset",
            last_name="User",
            role="planner",
        )

        def capture_delay(user_id, token, delivery_id):
            enqueued["user_id"] = user_id
            enqueued["token"] = token
            enqueued["delivery_id"] = delivery_id

        monkeypatch.setattr(
            "tasks.email_tasks.send_password_reset_email_task.delay", capture_delay
        )

        response = self.client.post(
            reverse("forgot-password"), {"email": "reset@example.com"}, format="json"
        )

        assert response.status_code == 202
        assert response.data == FORGOT_PASSWORD_SUCCESS_RESPONSE
        assert enqueued["user_id"]
        assert enqueued["token"]
        assert enqueued["delivery_id"]
        delivery = PasswordResetEmailDelivery.objects.get(id=enqueued["delivery_id"])
        assert delivery.status == PasswordResetEmailDelivery.Status.QUEUED
        assert delivery.user.email == "reset@example.com"
        assert delivery.email_hash != "reset@example.com"
        assert delivery.email_domain == "example.com"
        reset_token_record = PasswordResetToken.objects.get(user_id=enqueued["user_id"])
        assert reset_token_record.status == PasswordResetToken.Status.ACTIVE
        assert reset_token_record.jti
        assert reset_token_record.token_hash != enqueued["token"]
        assert mail.outbox == []

    @override_settings(
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
        DEFAULT_FROM_EMAIL="no-reply@example.test",
        FRONTEND_URL="https://app.example.test",
    )
    def test_forgot_password_nonexistent_email_returns_generic_without_enqueue(
        self, monkeypatch
    ):
        mail.outbox = []
        enqueued = []
        monkeypatch.setattr(
            "tasks.email_tasks.send_password_reset_email_task.delay",
            lambda *args: enqueued.append(args),
        )

        response = self.client.post(
            reverse("forgot-password"), {"email": "missing@example.com"}, format="json"
        )

        assert response.status_code == 202
        assert response.data == FORGOT_PASSWORD_SUCCESS_RESPONSE
        assert mail.outbox == []
        assert enqueued == []
        assert PasswordResetEmailDelivery.objects.count() == 0

    @override_settings(
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
        DEFAULT_FROM_EMAIL="no-reply@example.test",
        FRONTEND_URL="https://app.example.test",
    )
    def test_forgot_password_inactive_user_returns_generic_without_enqueue(
        self, monkeypatch
    ):
        mail.outbox = []
        enqueued = []
        monkeypatch.setattr(
            "tasks.email_tasks.send_password_reset_email_task.delay",
            lambda *args: enqueued.append(args),
        )
        DjangoUser.objects.create_user(
            email="inactive@example.com",
            password="StrongPass1!",
            first_name="Inactive",
            last_name="User",
            role="planner",
            is_active=False,
        )

        response = self.client.post(
            reverse("forgot-password"), {"email": "inactive@example.com"}, format="json"
        )

        assert response.status_code == 202
        assert response.data == FORGOT_PASSWORD_SUCCESS_RESPONSE
        assert mail.outbox == []
        assert enqueued == []
        assert PasswordResetEmailDelivery.objects.count() == 0

    def test_forgot_password_missing_user_logs_skip_telemetry(
        self, caplog, monkeypatch
    ):
        # The no-active-account decision lives in the application use case now;
        # the view surfaces the skip as telemetry (never to the response body,
        # which stays generic for anti-enumeration).
        enqueued = []
        monkeypatch.setattr(
            "tasks.email_tasks.send_password_reset_email_task.delay",
            lambda *args: enqueued.append(args),
        )
        caplog.set_level(logging.INFO, logger="interface.identity.views.password")

        response = self.client.post(
            reverse("forgot-password"), {"email": "missing@example.com"}, format="json"
        )

        assert response.status_code == 202
        assert response.data == FORGOT_PASSWORD_SUCCESS_RESPONSE
        assert enqueued == []
        skipped = [
            r for r in caplog.records if r.message == "forgot_password_email_skipped"
        ]
        assert len(skipped) == 1
        assert skipped[0].reason == "no_active_account"
        assert skipped[0].email_domain == "example.com"

    def test_forgot_password_validation_error_uses_standard_contract(self):
        response = self.client.post(
            reverse("forgot-password"), {"email": "not-an-email"}, format="json"
        )

        assert response.status_code == 400
        assert response.data["success"] is False
        assert response.data["code"] == "password_recovery_validation_failed"
        assert response.data["message"] == "Please fix the highlighted fields."
        assert "email" in response.data["field_errors"]

    @override_settings(
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
        DEFAULT_FROM_EMAIL="no-reply@example.test",
        FRONTEND_URL="https://app.example.test",
    )
    def test_forgot_password_does_not_log_reset_token(self, caplog, monkeypatch):
        mail.outbox = []
        enqueued = {}
        DjangoUser.objects.create_user(
            email="nolog@example.com",
            password="StrongPass1!",
            first_name="No",
            last_name="Log",
            role="planner",
        )

        def capture_delay(user_id, token, delivery_id):
            enqueued["user_id"] = user_id
            enqueued["token"] = token
            enqueued["delivery_id"] = delivery_id

        monkeypatch.setattr(
            "tasks.email_tasks.send_password_reset_email_task.delay", capture_delay
        )
        caplog.set_level(logging.INFO, logger="interface.identity.password_reset_email")

        response = self.client.post(
            reverse("forgot-password"), {"email": "nolog@example.com"}, format="json"
        )

        assert response.status_code == 202
        reset_token = enqueued["token"]
        assert reset_token
        assert reset_token not in caplog.text
        assert "/auth/reset-password?token=" not in caplog.text
        assert "nolog@example.com" not in caplog.text

    @override_settings(
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
        DEFAULT_FROM_EMAIL="no-reply@example.test",
        FRONTEND_URL="https://app.example.test",
    )
    def test_forgot_password_dispatch_failure_still_returns_generic(
        self, caplog, monkeypatch
    ):
        mail.outbox = []
        DjangoUser.objects.create_user(
            email="fail@example.com",
            password="StrongPass1!",
            first_name="Fail",
            last_name="User",
            role="planner",
        )

        def fail_delay(*args, **kwargs):
            raise RuntimeError("redis unavailable")

        monkeypatch.setattr(
            "tasks.email_tasks.send_password_reset_email_task.delay", fail_delay
        )
        caplog.set_level(
            logging.ERROR, logger="interface.identity.password_reset_email"
        )

        response = self.client.post(
            reverse("forgot-password"), {"email": "fail@example.com"}, format="json"
        )

        assert response.status_code == 202
        assert response.data == FORGOT_PASSWORD_SUCCESS_RESPONSE
        assert mail.outbox == []
        assert "password_reset_email_dispatch_failed" in caplog.text
        assert "forgot_password_email_dispatch_deferred" in caplog.text
        delivery = PasswordResetEmailDelivery.objects.get()
        assert delivery.status == PasswordResetEmailDelivery.Status.DEFERRED
        assert delivery.failure_reason == "RuntimeError"
        assert "/auth/reset-password?token=" not in caplog.text

    @override_settings(
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
        DEFAULT_FROM_EMAIL="no-reply@example.test",
        FRONTEND_URL="https://app.example.test",
    )
    def test_password_reset_email_task_sends_email_for_active_user(self, monkeypatch):
        mail.outbox = []
        sent = []

        class FakeResendEmailSender:
            def send(self, *, to, template, context):
                sent.append({"to": to, "template": template, "context": context})

        monkeypatch.setattr(
            "interface.identity.password_reset_email.ResendEmailSender",
            FakeResendEmailSender,
        )
        user = DjangoUser.objects.create_user(
            email="task-reset@example.com",
            password="StrongPass1!",
            first_name="Task",
            last_name="Reset",
            role="planner",
        )
        token = JWTTokenService().create_password_reset_token(str(user.id))
        delivery = _create_delivery(user)

        result = send_password_reset_email_task.apply(
            args=[str(user.id), token, str(delivery.id)]
        ).get()

        assert result is True
        delivery.refresh_from_db()
        assert delivery.status == PasswordResetEmailDelivery.Status.SENT
        assert delivery.attempts == 1
        assert delivery.sent_at is not None
        assert mail.outbox == []
        assert sent == [
            {
                "to": "task-reset@example.com",
                "template": "password_reset",
                "context": {
                    "reset_url": f"https://app.example.test/auth/reset-password?token={token}",
                    "expiration": "1 hour",
                },
            }
        ]

    @override_settings(
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
        DEFAULT_FROM_EMAIL="no-reply@example.test",
        FRONTEND_URL="https://app.example.test",
    )
    def test_password_reset_email_task_skips_missing_or_inactive_user(self):
        mail.outbox = []
        inactive_user = DjangoUser.objects.create_user(
            email="inactive-task-reset@example.com",
            password="StrongPass1!",
            first_name="Inactive",
            last_name="Task",
            role="planner",
            is_active=False,
        )

        missing_result = send_password_reset_email_task.apply(
            args=[str(uuid.uuid4()), "token"]
        ).get()
        inactive_result = send_password_reset_email_task.apply(
            args=[str(inactive_user.id), "token"]
        ).get()

        assert missing_result is False
        assert inactive_result is False
        assert mail.outbox == []

    @override_settings(
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
        DEFAULT_FROM_EMAIL="no-reply@example.test",
        FRONTEND_URL="https://app.example.test",
    )
    def test_password_reset_email_delivery_failure_is_recorded(
        self, monkeypatch, caplog
    ):
        user = DjangoUser.objects.create_user(
            email="task-fail@example.com",
            password="StrongPass1!",
            first_name="Task",
            last_name="Fail",
            role="planner",
        )
        delivery = _create_delivery(user)
        token = JWTTokenService().create_password_reset_token(str(user.id))

        class FailingResendEmailSender:
            def send(self, *, to, template, context):
                raise RuntimeError("provider unavailable")

        monkeypatch.setattr(
            "interface.identity.password_reset_email.ResendEmailSender",
            FailingResendEmailSender,
        )
        caplog.set_level(
            logging.ERROR, logger="interface.identity.password_reset_email"
        )

        with pytest.raises(RuntimeError):
            send_password_reset_email(
                str(user.id),
                token,
                delivery_id=str(delivery.id),
                task_id="task-1",
                attempt=2,
            )

        delivery.refresh_from_db()
        assert delivery.status == PasswordResetEmailDelivery.Status.FAILED
        assert delivery.failure_reason == "RuntimeError"
        assert delivery.attempts == 2
        assert delivery.failed_at is not None
        assert "password_reset_email_failed" in caplog.text
        assert token not in caplog.text
        assert "task-fail@example.com" not in caplog.text

    @override_settings(
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
        DEFAULT_FROM_EMAIL="no-reply@example.test",
        FRONTEND_URL="https://app.example.test",
    )
    def test_password_reset_email_task_does_not_log_token(self, caplog, monkeypatch):
        mail.outbox = []
        sent = []

        class FakeResendEmailSender:
            def send(self, *, to, template, context):
                sent.append({"to": to, "template": template, "context": context})

        monkeypatch.setattr(
            "interface.identity.password_reset_email.ResendEmailSender",
            FakeResendEmailSender,
        )
        user = DjangoUser.objects.create_user(
            email="task-nolog@example.com",
            password="StrongPass1!",
            first_name="Task",
            last_name="NoLog",
            role="planner",
        )
        token = JWTTokenService().create_password_reset_token(str(user.id))
        caplog.set_level(logging.INFO, logger="interface.identity.password_reset_email")

        result = send_password_reset_email_task.apply(args=[str(user.id), token]).get()

        assert result is True
        assert sent
        assert token not in caplog.text
        assert "/auth/reset-password?token=" not in caplog.text

    def test_reset_password_missing_token_returns_controlled_field_error(self):
        response = self.client.post(
            reverse("reset-password"),
            {"new_password": "ValidPass2024!"},
            format="json",
        )

        assert response.status_code == 400
        assert response.data["success"] is False
        assert response.data["code"] == "password_reset_validation_failed"
        assert response.data["message"] == "Please fix the highlighted fields."
        assert "token" in response.data["field_errors"]

    def test_reset_password_weak_password_returns_new_password_field_error(self):
        token = JWTTokenService().create_password_reset_token(str(uuid.uuid4()))

        response = self.client.post(
            reverse("reset-password"),
            {"token": token, "new_password": "weak"},
            format="json",
        )

        assert response.status_code == 400
        assert response.data["success"] is False
        assert response.data["code"] == "password_reset_validation_failed"
        assert response.data["message"] == "Please fix the highlighted fields."
        assert "new_password" in response.data["field_errors"]

    def test_reset_password_invalid_token_returns_token_invalid_response(self):
        response = self.client.post(
            reverse("reset-password"),
            {"token": "not-a-valid-token", "new_password": "ValidPass2024!"},
            format="json",
        )

        assert response.status_code == 400
        assert response.data == PASSWORD_RESET_TOKEN_INVALID_RESPONSE

    def test_reset_password_missing_user_returns_same_token_invalid_response(self):
        token = JWTTokenService().create_password_reset_token(str(uuid.uuid4()))

        response = self.client.post(
            reverse("reset-password"),
            {"token": token, "new_password": "ValidPass2024!"},
            format="json",
        )

        assert response.status_code == 400
        assert response.data == PASSWORD_RESET_TOKEN_INVALID_RESPONSE

    def test_reset_password_inactive_user_returns_same_token_invalid_response(self):
        user = DjangoUser.objects.create_user(
            email="inactive-reset@example.com",
            password="StrongPass1!",
            first_name="Inactive",
            last_name="Reset",
            role="planner",
            is_active=False,
        )
        token = _issue_reset_token(user)

        response = self.client.post(
            reverse("reset-password"),
            {"token": token, "new_password": "ValidPass2024!"},
            format="json",
        )

        assert response.status_code == 400
        assert response.data == PASSWORD_RESET_TOKEN_INVALID_RESPONSE

    def test_reset_password_valid_token_resets_password_successfully(self):
        user = DjangoUser.objects.create_user(
            email="valid-reset@example.com",
            password="OldPass1!",
            first_name="Valid",
            last_name="Reset",
            role="planner",
        )
        token = _issue_reset_token(user)

        response = self.client.post(
            reverse("reset-password"),
            {"token": token, "new_password": "NewValidPass2024!"},
            format="json",
        )

        user.refresh_from_db()
        reset_token = PasswordResetToken.objects.get(user=user)
        assert response.status_code == 200
        assert response.data == {
            "success": True,
            "code": "password_reset_completed",
            "message": "Password updated successfully.",
            "data": {"status": "password_reset"},
            "status": "password_reset",
        }
        assert user.check_password("NewValidPass2024!") is True
        history_entry = PasswordHistoryEntry.objects.get(user=user)
        assert self.hasher.verify(
            PlainPassword("NewValidPass2024!"),
            PasswordHash(history_entry.password_hash),
        )
        outbox = IdentityDomainEventOutbox.objects.get(
            aggregate_id=user.id,
            event_type="UserPasswordChanged",
        )
        assert outbox.aggregate_version == 1
        assert reset_token.status == PasswordResetToken.Status.USED
        assert reset_token.used_at is not None
        assert reset_token.used_ip_hash
        assert publish_identity_domain_event(outbox.id) is True
        user.refresh_from_db()
        outbox.refresh_from_db()
        assert user.auth_token_version == 1
        assert outbox.status == IdentityDomainEventOutbox.Status.PUBLISHED

    def test_reset_password_token_cannot_be_reused(self):
        user = DjangoUser.objects.create_user(
            email="reuse-reset@example.com",
            password="OldPass1!",
            first_name="Reuse",
            last_name="Reset",
            role="planner",
        )
        token = _issue_reset_token(user)

        first_response = self.client.post(
            reverse("reset-password"),
            {"token": token, "new_password": "NewValidPass2024!"},
            format="json",
        )
        second_response = self.client.post(
            reverse("reset-password"),
            {"token": token, "new_password": "AnotherValidPass2024!"},
            format="json",
        )

        user.refresh_from_db()
        reset_token = PasswordResetToken.objects.get(user=user)
        assert first_response.status_code == 200
        assert second_response.status_code == 400
        assert second_response.data == PASSWORD_RESET_TOKEN_INVALID_RESPONSE
        assert user.check_password("NewValidPass2024!") is True
        assert reset_token.status == PasswordResetToken.Status.USED

    def test_reset_password_rejects_recently_used_password(self):
        user = DjangoUser.objects.create_user(
            email="history-reset@example.com",
            password="OldPass2024!!",
            first_name="History",
            last_name="Reset",
            role="planner",
        )
        token = _issue_reset_token(user)

        response = self.client.post(
            reverse("reset-password"),
            {"token": token, "new_password": "OldPass2024!!"},
            format="json",
        )

        user.refresh_from_db()
        assert response.status_code == 400
        assert response.data["code"] == "password_reset_validation_failed"
        assert response.data["field_errors"] == {
            "new_password": ["Choose a password you have not used recently."]
        }
        assert user.check_password("OldPass2024!!") is True
        assert PasswordHistoryEntry.objects.filter(user=user).count() == 0

    def test_reset_password_revoked_and_expired_tokens_share_invalid_response(self):
        user = DjangoUser.objects.create_user(
            email="invalid-state-reset@example.com",
            password="OldPass1!",
            first_name="Invalid",
            last_name="State",
            role="planner",
        )
        revoked_token = _issue_reset_token(user)
        PasswordResetToken.objects.filter(user=user).update(
            status=PasswordResetToken.Status.REVOKED
        )
        expired_token = _issue_reset_token(user)
        PasswordResetToken.objects.filter(
            user=user, status=PasswordResetToken.Status.ACTIVE
        ).update(expires_at=timezone.now() - timedelta(minutes=1))

        revoked_response = self.client.post(
            reverse("reset-password"),
            {"token": revoked_token, "new_password": "ValidPass2024!"},
            format="json",
        )
        expired_response = self.client.post(
            reverse("reset-password"),
            {"token": expired_token, "new_password": "ValidPass2024!"},
            format="json",
        )

        assert revoked_response.status_code == 400
        assert expired_response.status_code == 400
        assert revoked_response.data == expired_response.data
        assert revoked_response.data == PASSWORD_RESET_TOKEN_INVALID_RESPONSE

    def test_new_reset_request_revokes_previous_active_token(self):
        user = DjangoUser.objects.create_user(
            email="new-link-reset@example.com",
            password="OldPass1!",
            first_name="New",
            last_name="Link",
            role="planner",
        )
        first_token = _issue_reset_token(user)
        second_token = _issue_reset_token(user)

        first_record = PasswordResetToken.objects.get(
            token_hash=password_reset_token_hash(first_token)
        )
        second_record = PasswordResetToken.objects.get(
            token_hash=password_reset_token_hash(second_token)
        )

        assert first_record.status == PasswordResetToken.Status.REVOKED
        assert second_record.status == PasswordResetToken.Status.ACTIVE

    def test_password_reset_token_raw_value_is_not_stored_or_logged(self, caplog):
        user = DjangoUser.objects.create_user(
            email="raw-token-reset@example.com",
            password="OldPass1!",
            first_name="Raw",
            last_name="Token",
            role="planner",
        )
        caplog.set_level(
            logging.INFO, logger="infrastructure.identity.jwt_token_service"
        )

        token = _issue_reset_token(user)

        record = PasswordResetToken.objects.get(user=user)
        stored_values = [str(record.jti), record.token_hash]
        assert token not in stored_values
        assert token not in caplog.text
        assert "/auth/reset-password?token=" not in caplog.text

    def test_reset_password_token_errors_do_not_expose_account_existence(self):
        inactive_user = DjangoUser.objects.create_user(
            email="hidden-reset@example.com",
            password="StrongPass1!",
            first_name="Hidden",
            last_name="Reset",
            role="planner",
            is_active=False,
        )
        missing_user_token = JWTTokenService().create_password_reset_token(
            str(uuid.uuid4())
        )
        inactive_user_token = _issue_reset_token(inactive_user)

        missing_response = self.client.post(
            reverse("reset-password"),
            {"token": missing_user_token, "new_password": "ValidPass2024!"},
            format="json",
        )
        inactive_response = self.client.post(
            reverse("reset-password"),
            {"token": inactive_user_token, "new_password": "ValidPass2024!"},
            format="json",
        )

        assert missing_response.status_code == 400
        assert inactive_response.status_code == 400
        assert missing_response.data == inactive_response.data

    def test_assign_role_requires_admin_permission(self):
        user = DjangoUser.objects.create_user(
            email="not-admin-role@example.com",
            password="StrongPass1!",
            role="planner",
        )
        target_id = uuid.uuid4()
        self.client.force_authenticate(user=user)

        response = self.client.post(
            reverse("assign-role", kwargs={"user_id": target_id}),
            {"new_role": "vendor"},
            format="json",
        )

        assert response.status_code == 403

    def test_admin_account_action_routes_call_use_cases(self, monkeypatch):
        admin = DjangoUser.objects.create_user(
            email="admin-actions@example.com",
            password="StrongPass1!",
            role="admin",
        )
        target_id = uuid.uuid4()
        calls = []

        class UseCase:
            def __init__(self, name):
                self.name = name

            def execute(self, cmd):
                calls.append((self.name, cmd))

        monkeypatch.setattr(
            "interface.identity.views.account_admin.get_assign_role_use_case",
            lambda: UseCase("assign"),
        )
        monkeypatch.setattr(
            "interface.identity.views.account_admin.get_suspend_account_use_case",
            lambda: UseCase("suspend"),
        )
        monkeypatch.setattr(
            "interface.identity.views.account_admin.get_restore_account_use_case",
            lambda: UseCase("restore"),
        )
        monkeypatch.setattr(
            "interface.identity.views.account_admin.get_reactivate_account_use_case",
            lambda: UseCase("reactivate"),
        )
        monkeypatch.setattr(
            "interface.identity.views.account_admin.get_unlock_account_use_case",
            lambda: UseCase("unlock"),
        )
        self.client.force_authenticate(user=admin)

        responses = [
            self.client.post(
                reverse("assign-role", kwargs={"user_id": target_id}),
                {"new_role": "vendor"},
                format="json",
            ),
            self.client.post(
                reverse("suspend-account", kwargs={"user_id": target_id}),
                {"reason": "policy violation"},
                format="json",
            ),
            self.client.post(
                reverse("restore-account", kwargs={"user_id": target_id}),
                {"reason": "suspension lifted"},
                format="json",
            ),
            self.client.post(
                reverse("reactivate-account", kwargs={"user_id": target_id}),
                {"reason": "appeal accepted"},
                format="json",
            ),
            self.client.post(
                reverse("unlock-account", kwargs={"user_id": target_id}),
                {"reason": "manual review"},
                format="json",
            ),
        ]

        assert [response.status_code for response in responses] == [
            200,
            200,
            200,
            200,
            200,
        ]
        assert [call[0] for call in calls] == [
            "assign",
            "suspend",
            "restore",
            "reactivate",
            "unlock",
        ]
        assert all(call[1].actor_id == admin.id for call in calls)
        assert all(call[1].target_user_id == target_id for call in calls)

    def test_security_routes_call_authenticated_use_cases(self, monkeypatch):
        user = DjangoUser.objects.create_user(
            email="security-actions@example.com",
            password="StrongPass1!",
            role="planner",
        )
        calls = []

        class VoidUseCase:
            def __init__(self, name):
                self.name = name

            def execute(self, cmd):
                calls.append((self.name, cmd))

        class CodesUseCase(VoidUseCase):
            def execute(self, cmd):
                calls.append((self.name, cmd))
                return ("alpha-code", "bravo-code")

        monkeypatch.setattr(
            "interface.identity.views.security.get_change_password_use_case",
            lambda: VoidUseCase("change_password"),
        )
        monkeypatch.setattr(
            "interface.identity.views.security.get_disable_mfa_use_case",
            lambda: VoidUseCase("disable_mfa"),
        )
        monkeypatch.setattr(
            "interface.identity.views.security.get_generate_recovery_codes_use_case",
            lambda: CodesUseCase("generate_codes"),
        )
        monkeypatch.setattr(
            "interface.identity.views.security.get_regenerate_recovery_codes_use_case",
            lambda: CodesUseCase("regenerate_codes"),
        )
        # MFA-management routes require a fresh step-up grant on the access
        # token (the P0 step-up gate), so authenticate with one.
        self.client.force_authenticate(user=user, token={"step_up": True})

        responses = [
            self.client.post(
                reverse("change-password"),
                {"current_password": "StrongPass1!", "new_password": "NewStrongPass1!"},
                format="json",
            ),
            self.client.post(reverse("2fa-disable"), {}, format="json"),
            self.client.post(
                reverse("2fa-recovery-codes"), {"count": 2}, format="json"
            ),
            self.client.post(
                reverse("2fa-recovery-codes-regenerate"), {"count": 2}, format="json"
            ),
        ]

        assert [response.status_code for response in responses] == [200, 200, 200, 200]
        assert [call[0] for call in calls] == [
            "change_password",
            "disable_mfa",
            "generate_codes",
            "regenerate_codes",
        ]
        assert responses[2].data["data"]["codes"] == ["alpha-code", "bravo-code"]
        assert responses[3].data["data"]["codes"] == ["alpha-code", "bravo-code"]

    def test_email_verification_request_public_by_email_is_generic(self, monkeypatch):
        requested = []

        class UseCase:
            def execute(self, *, email):
                requested.append(str(email))

        monkeypatch.setattr(
            "interface.identity.views.verification.get_request_email_verification_by_email_use_case",
            lambda: UseCase(),
        )

        response = self.client.post(
            reverse("request-email-verification"),
            {"email": "public-verify@example.com"},
            format="json",
        )

        assert response.status_code == 202
        assert response.data["success"] is True
        assert response.data["code"] == "email_verification_requested"
        assert requested == ["public-verify@example.com"]

    def test_email_verification_request_unknown_email_still_returns_generic(
        self, monkeypatch
    ):
        # Anti-enumeration: the public path answers 202 even when no unverified
        # account owns the address (the use case returns False for unknown or
        # already-verified addresses, and the view must not leak that).
        class UseCase:
            def execute(self, *, email):
                return False

        monkeypatch.setattr(
            "interface.identity.views.verification.get_request_email_verification_by_email_use_case",
            lambda: UseCase(),
        )

        response = self.client.post(
            reverse("request-email-verification"),
            {"email": "nobody@example.com"},
            format="json",
        )

        assert response.status_code == 202
        assert response.data["code"] == "email_verification_requested"

    def test_email_verification_request_anonymous_without_email_returns_400(self):
        response = self.client.post(
            reverse("request-email-verification"), {}, format="json"
        )

        assert response.status_code == 400
        assert response.data["success"] is False
        assert response.data["code"] == "email_verification_request_failed"

    def test_email_verification_request_invalid_email_format_returns_400(self):
        response = self.client.post(
            reverse("request-email-verification"),
            {"email": "not-an-email"},
            format="json",
        )

        assert response.status_code == 400
        assert response.data["code"] == "email_verification_request_failed"

    def test_email_verification_request_by_email_handles_sender_configuration_error(
        self, monkeypatch
    ):
        # A missing/misconfigured FRONTEND_URL surfaces as ValueError from the
        # sender; the public request endpoint must degrade to the standard 400
        # contract instead of a 500.
        class FailingUseCase:
            def execute(self, *, email):
                raise ValueError("FRONTEND_URL is not configured")

        monkeypatch.setattr(
            "interface.identity.views.verification.get_request_email_verification_by_email_use_case",
            lambda: FailingUseCase(),
        )

        response = self.client.post(
            reverse("request-email-verification"),
            {"email": "config-error@example.com"},
            format="json",
        )

        assert response.status_code == 400
        assert response.data["code"] == "email_verification_request_failed"

    def test_email_verification_request_is_ip_and_email_throttled(
        self, monkeypatch, settings
    ):
        cache.clear()
        user = DjangoUser.objects.create_user(
            email="verification-throttle@example.com",
            password="StrongPass1!",
            role="planner",
        )

        class UseCase:
            def execute(self, *, user_id):
                assert user_id == user.id
                # Honor the real use case's contract — the view reads the
                # challenge id from the returned result.
                return RequestEmailVerificationResult(
                    token=EmailVerificationToken("verification-token"),
                    challenge_id="challenge-123",
                )

        settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]["email_verification_ip"] = (
            "1/min"
        )
        settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"][
            "email_verification_email"
        ] = "100/hour"
        monkeypatch.setattr(
            "interface.identity.views.verification.get_request_email_verification_use_case",
            lambda: UseCase(),
        )
        self.client.force_authenticate(user=user)

        first = self.client.post(
            reverse("request-email-verification"), REMOTE_ADDR="203.0.113.88"
        )
        second = self.client.post(
            reverse("request-email-verification"), REMOTE_ADDR="203.0.113.88"
        )

        assert first.status_code == 202
        assert second.status_code == 429
        assert second.data["code"] == "email_verification_rate_limited"

    def test_email_verification_resend_cooldown_returns_rate_limited(self, monkeypatch):
        from domain.identity.verification import VerificationResendTooSoon

        user = DjangoUser.objects.create_user(
            email="verification-resend@example.com",
            password="StrongPass1!",
            role="planner",
        )
        challenge_id = uuid.uuid4()

        class UseCase:
            def execute(self, *, challenge_id, user_id):
                raise VerificationResendTooSoon(
                    "Verification challenge cannot be resent yet"
                )

        monkeypatch.setattr(
            "interface.identity.views.verification.get_resend_email_verification_use_case",
            lambda: UseCase(),
        )
        self.client.force_authenticate(user=user)

        response = self.client.post(
            reverse("resend-email-verification", kwargs={"challenge_id": challenge_id})
        )

        assert response.status_code == 429
        assert response.data["code"] == "email_verification_resend_too_soon"

    def _issue_email_verification_token(self, user: DjangoUser) -> str:
        challenge = VerificationPolicy(
            code_key=verification_code_hmac_key()
        ).issue_challenge(
            user_id=user.id,
            purpose=VerificationPurpose.EMAIL,
            code=VerificationCode(str(uuid.uuid4())),
        )
        DjangoVerificationChallengeRepository().save(challenge)
        return JWTTokenService().create_email_verification_token(
            str(user.id), str(challenge.id)
        )

    def test_verify_email_consumes_token_and_allows_login(self):
        # Regression: new accounts are unverified (PENDING_VERIFICATION) and
        # cannot log in until the email is verified. The public verify endpoint
        # is the only way to reach ACTIVE, so a verified account must log in.
        user = DjangoUser.objects.create_user(
            email="verify-login@example.com",
            password="StrongPass1!",
            first_name="Verify",
            last_name="Login",
            role="planner",
        )
        token = self._issue_email_verification_token(user)

        response = self.client.post(
            reverse("verify-email"), {"token": token}, format="json"
        )

        assert response.status_code == 200
        assert response.data["success"] is True
        assert response.data["code"] == "email_verified"
        user.refresh_from_db()
        assert user.is_verified is True
        assert user.status == "active"

        login_response = self.client.post(
            reverse("login"),
            {"email": "verify-login@example.com", "password": "StrongPass1!"},
            format="json",
        )
        assert login_response.status_code == 200
        assert login_response.data["code"] == "login_completed"

    def test_verify_email_get_query_param_completes_verification(self):
        user = DjangoUser.objects.create_user(
            email="verify-get@example.com",
            password="StrongPass1!",
            first_name="Verify",
            last_name="Get",
            role="planner",
        )
        token = self._issue_email_verification_token(user)

        response = self.client.get(reverse("verify-email"), {"token": token})

        assert response.status_code == 200
        assert response.data["code"] == "email_verified"
        user.refresh_from_db()
        assert user.is_verified is True

    def test_verify_email_invalid_token_returns_controlled_error(self):
        response = self.client.post(
            reverse("verify-email"),
            {"token": "not-a-valid-token"},
            format="json",
        )

        assert response.status_code == 400
        assert response.data["success"] is False
        assert response.data["code"] == "email_verification_invalid"

    def test_verify_email_missing_token_returns_controlled_error(self):
        response = self.client.post(reverse("verify-email"), {}, format="json")

        assert response.status_code == 400
        assert response.data["code"] == "email_verification_invalid"

    def test_register_dispatches_email_verification(self, monkeypatch):
        requested = []

        class UseCase:
            def execute(self, *, user_id):
                requested.append(user_id)

        monkeypatch.setattr(
            "interface.identity.views.auth.get_request_email_verification_use_case",
            lambda: UseCase(),
        )

        response = self.client.post(
            reverse("register"),
            {
                "email": "verify-dispatch@example.com",
                "password": "StrongPass1!",
                "first_name": "Verify",
                "last_name": "Dispatch",
                "role": "planner",
            },
            format="json",
        )

        assert response.status_code == 201
        assert response.data["success"] is True
        assert response.data["data"]["user"]["email_verification_sent"] is True
        assert len(requested) == 1
        user = DjangoUser.objects.get(email="verify-dispatch@example.com")
        assert requested[0] == user.id

    def test_register_verification_email_failure_keeps_registration(
        self, monkeypatch, caplog
    ):
        class FailingUseCase:
            def execute(self, *, user_id):
                raise RuntimeError("sender down")

        monkeypatch.setattr(
            "interface.identity.views.auth.get_request_email_verification_use_case",
            lambda: FailingUseCase(),
        )
        caplog.set_level(logging.ERROR, logger="interface.identity.views.auth")

        response = self.client.post(
            reverse("register"),
            {
                "email": "verify-fail@example.com",
                "password": "StrongPass1!",
                "first_name": "Verify",
                "last_name": "Fail",
                "role": "planner",
            },
            format="json",
        )

        assert response.status_code == 201
        assert response.data["success"] is True
        assert response.data["data"]["user"]["email_verification_sent"] is False
        assert DjangoUser.objects.filter(email="verify-fail@example.com").exists()
        assert any(
            record.message == "registration_verification_email_failed"
            for record in caplog.records
        )

    def test_change_email_success_issues_challenge_and_invalidates_session(
        self, monkeypatch
    ):
        user = DjangoUser.objects.create_user(
            email="change-email@example.com",
            password="StrongPass1!",
            first_name="Change",
            last_name="Email",
            role="planner",
            is_verified=True,
            status="active",
        )
        sent = []

        class Sender:
            def send_email_verification(self, *, to, token):
                sent.append((to, token))

        monkeypatch.setattr(
            "interface.identity.services.DjangoEmailVerificationSender", Sender
        )
        self.client.force_authenticate(user=user)

        response = self.client.post(
            reverse("change-email"),
            {"email": "new-address@example.com", "password": "StrongPass1!"},
            format="json",
        )

        assert response.status_code == 200
        assert response.data["success"] is True
        assert response.data["code"] == "email_change_requested"
        assert response.data["data"]["challenge_id"]
        user.refresh_from_db()
        assert user.email == "new-address@example.com"
        assert user.status == "pending_verification"
        assert user.auth_token_version == 1
        assert len(sent) == 1
        assert sent[0][0] == "new-address@example.com"
        # The challenge is EMAIL_CHANGE-purpose so the generic verify endpoint
        # cannot accidentally satisfy it with the wrong flow.
        challenge = DjangoVerificationChallengeRepository().get(
            uuid.UUID(response.data["data"]["challenge_id"])
        )
        assert challenge.purpose is VerificationPurpose.EMAIL_CHANGE
        assert IdentityDomainEventOutbox.objects.filter(
            aggregate_id=user.id,
            event_type="UserEmailChanged",
        ).exists()

    def test_change_email_requires_current_password_for_password_account(self):
        user = DjangoUser.objects.create_user(
            email="change-email-pw@example.com",
            password="StrongPass1!",
            first_name="Change",
            last_name="Email",
            role="planner",
            is_verified=True,
            status="active",
        )
        self.client.force_authenticate(user=user)

        response = self.client.post(
            reverse("change-email"),
            {"email": "new-address@example.com"},
            format="json",
        )

        assert response.status_code == 400
        assert response.data["code"] == "invalid_credentials"
        user.refresh_from_db()
        assert user.email == "change-email-pw@example.com"

    def test_change_email_wrong_password_rejected(self):
        user = DjangoUser.objects.create_user(
            email="change-email-wrong@example.com",
            password="StrongPass1!",
            first_name="Change",
            last_name="Email",
            role="planner",
            is_verified=True,
            status="active",
        )
        self.client.force_authenticate(user=user)

        response = self.client.post(
            reverse("change-email"),
            {"email": "new-address@example.com", "password": "WrongPass1!"},
            format="json",
        )

        assert response.status_code == 400
        assert response.data["code"] == "invalid_credentials"
        user.refresh_from_db()
        assert user.email == "change-email-wrong@example.com"

    def test_change_email_rejects_address_owned_by_another_account(self):
        user = DjangoUser.objects.create_user(
            email="change-email-dupe@example.com",
            password="StrongPass1!",
            first_name="Change",
            last_name="Email",
            role="planner",
            is_verified=True,
            status="active",
        )
        DjangoUser.objects.create_user(
            email="taken@example.com",
            password="StrongPass1!",
            first_name="Taken",
            last_name="User",
            role="planner",
        )
        self.client.force_authenticate(user=user)

        response = self.client.post(
            reverse("change-email"),
            {"email": "taken@example.com", "password": "StrongPass1!"},
            format="json",
        )

        assert response.status_code == 400
        assert response.data["code"] == "email_change_validation_failed"
        user.refresh_from_db()
        assert user.email == "change-email-dupe@example.com"
