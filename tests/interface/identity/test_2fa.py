from copy import deepcopy
from typing import ClassVar
from unittest.mock import Mock

import pyotp
import pytest
from django.conf import settings as django_settings
from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from domain.identity.mfa import TOTPSecret
from infrastructure.identity.django_user_repository import DjangoUserRepository
from interface.identity.models import User

pytestmark = pytest.mark.django_db


class _KeyProvider:
    """Stateless stand-in for the Vault-backed envelope key provider."""

    _PREFIX = b"wrapped:"

    def wrap_dek(self, dek):
        return self._PREFIX + dek

    def unwrap_dek(self, wrapped):
        return wrapped[len(self._PREFIX) :]


def _mfa_enrollment_throttle_config(rate: str) -> dict:
    config = deepcopy(django_settings.REST_FRAMEWORK)
    config["DEFAULT_THROTTLE_RATES"] = {
        **config.get("DEFAULT_THROTTLE_RATES", {}),
        "two_factor_enrollment": rate,
    }
    return config


class TestTwoFactor:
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
            "interface.identity.services.DjangoUserRepository",
            django_user_repository_factory,
        )
        monkeypatch.setattr(
            "interface.identity.services.RedisTokenBlacklist", InMemoryTokenBlacklist
        )
        self.repo = DjangoUserRepository(key_provider=_KeyProvider())
        self.client = APIClient()

    def test_enable_2fa_returns_secret_and_qr(self):
        user = User.objects.create_user(
            email="t@t.com",
            password="StrongPass1",
            first_name="T",
            last_name="User",
            role="planner",
            is_verified=True,
        )
        self.client.force_authenticate(user=user)
        url = reverse("2fa-enable")
        response = self.client.post(url)
        assert response.status_code == 200
        assert response.data["success"] is True
        assert response.data["code"] == "mfa_setup_started"
        assert "secret" in response.data["data"]
        assert "provisioning_uri" in response.data["data"]

    def test_enable_2fa_is_throttled_by_user_and_ip(self):
        cache.clear()
        user = User.objects.create_user(
            email="mfa-enable-throttle@example.com",
            password="StrongPass1",
            first_name="T",
            last_name="User",
            role="planner",
            is_verified=True,
        )
        self.client.force_authenticate(user=user)
        url = reverse("2fa-enable")

        with override_settings(REST_FRAMEWORK=_mfa_enrollment_throttle_config("1/min")):
            first_response = self.client.post(url, REMOTE_ADDR="198.51.100.20")
            second_response = self.client.post(url, REMOTE_ADDR="198.51.100.20")

        assert first_response.status_code == 200
        assert second_response.status_code == 429
        assert second_response.data["code"] == "mfa_rate_limited"

    def test_verify_setup_with_valid_code(self):
        user = User.objects.create_user(
            email="t@t.com",
            password="StrongPass1",
            first_name="T",
            last_name="User",
            role="planner",
            is_verified=True,
        )
        self.client.force_authenticate(user=user)

        # Enable 2FA (gets secret)
        enable_url = reverse("2fa-enable")
        resp = self.client.post(enable_url)
        secret = resp.data["data"]["secret"]

        # Generate valid TOTP code
        totp = pyotp.TOTP(secret)
        valid_code = totp.now()

        # Verify setup
        verify_url = reverse("2fa-verify-setup")
        resp = self.client.post(verify_url, {"token": valid_code}, format="json")
        assert resp.status_code == 200
        assert resp.data["success"] is True
        assert resp.data["code"] == "mfa_enabled"

        user.refresh_from_db()
        assert user.two_factor_enabled is True

    def test_verify_2fa_setup_is_throttled_by_user_and_ip(self):
        cache.clear()
        user = User.objects.create_user(
            email="mfa-verify-throttle@example.com",
            password="StrongPass1",
            first_name="T",
            last_name="User",
            role="planner",
            is_verified=True,
        )
        self.client.force_authenticate(user=user)

        enable_response = self.client.post(reverse("2fa-enable"))
        secret = enable_response.data["data"]["secret"]
        token = pyotp.TOTP(secret).now()

        with override_settings(REST_FRAMEWORK=_mfa_enrollment_throttle_config("1/min")):
            first_response = self.client.post(
                reverse("2fa-verify-setup"),
                {"token": token},
                format="json",
                REMOTE_ADDR="198.51.100.21",
            )
            second_response = self.client.post(
                reverse("2fa-verify-setup"),
                {"token": token},
                format="json",
                REMOTE_ADDR="198.51.100.21",
            )

        assert first_response.status_code == 200
        assert second_response.status_code == 429
        assert second_response.data["code"] == "mfa_rate_limited"

    def test_login_with_2fa_flow(self, settings):
        # Ensure Django settings are available
        settings.SECRET_KEY = "test-secret-key-for-jwt-32bytes!"

        # Create user with 2FA enabled
        secret = pyotp.random_base32()
        user = User.objects.create_user(
            email="t@t.com",
            password="StrongPass1",
            first_name="T",
            last_name="User",
            role="planner",
            is_verified=True,
        )
        self.repo.set_totp_secret(user.id, TOTPSecret(secret))

        # Step 1: normal login should return temp token
        login_url = reverse("login")
        resp = self.client.post(
            login_url,
            {"email": "t@t.com", "password": "StrongPass1"},
            format="json",
        )
        assert resp.status_code == 200
        assert resp.data["success"] is True
        assert resp.data["code"] == "mfa_required"
        assert resp.data["data"]["requires_2fa"] is True
        # The temp token must only travel via the HttpOnly cookie, never in the
        # JSON response body. The APIClient stores response cookies, so step 2
        # can rely on the mfa_temp_token cookie alone.
        assert "temp_token" not in resp.data["data"]
        temp_token = resp.cookies["mfa_temp_token"].value
        assert temp_token
        assert resp.cookies["mfa_temp_token"]["httponly"] is True

        # Step 2: complete 2FA (temp token flows via the HttpOnly cookie)
        code = pyotp.TOTP(secret).now()
        two_fa_url = reverse("2fa-login")
        resp = self.client.post(
            two_fa_url,
            {"token": code},
            format="json",
        )
        assert resp.status_code == 200
        assert resp.data["success"] is True
        assert resp.data["code"] == "mfa_login_completed"
        assert "access" in resp.data["data"]


class _FakeAuthToken:
    def __init__(self, step_up=False):
        self._step_up = step_up

    def get(self, key, default=None):
        if key == "step_up":
            return self._step_up
        return default


class TestStepUpProtection:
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
            "interface.identity.services.DjangoUserRepository",
            django_user_repository_factory,
        )
        monkeypatch.setattr(
            "interface.identity.services.RedisTokenBlacklist", InMemoryTokenBlacklist
        )
        self.client = APIClient()

    def _user(self, **kwargs):
        return User.objects.create_user(
            email=kwargs.pop("email", "step@example.com"),
            password=kwargs.pop("password", "StrongPass1"),
            first_name="Step",
            last_name="User",
            role="planner",
            is_verified=True,
            **kwargs,
        )

    def test_disable_mfa_requires_step_up(self):
        user = self._user(two_factor_enabled=True)
        self.client.force_authenticate(user=user, token=_FakeAuthToken(step_up=False))

        response = self.client.post(reverse("2fa-disable"))

        assert response.status_code == 403
        assert response.data["code"] == "step_up_required"
        user.refresh_from_db()
        assert user.two_factor_enabled is True

    def test_generate_recovery_codes_requires_step_up(self):
        user = self._user()
        self.client.force_authenticate(user=user, token=_FakeAuthToken(step_up=False))

        for url_name in ("2fa-recovery-codes", "2fa-recovery-codes-regenerate"):
            response = self.client.post(reverse(url_name))
            assert response.status_code == 403
            assert response.data["code"] == "step_up_required"

    def test_disable_mfa_allowed_with_step_up(self):
        user = self._user(two_factor_enabled=True)
        self.client.force_authenticate(user=user, token=_FakeAuthToken(step_up=True))

        response = self.client.post(reverse("2fa-disable"))

        assert response.status_code == 200
        assert response.data["code"] == "mfa_disabled"
        user.refresh_from_db()
        assert user.two_factor_enabled is False

    def _enroll_new_secret(self):
        enable_response = self.client.post(reverse("2fa-enable"))
        assert enable_response.status_code == 200
        secret = enable_response.data["data"]["secret"]
        return pyotp.TOTP(secret).now()

    def test_replacing_authenticator_requires_step_up(self):
        user = self._user(two_factor_enabled=True)
        self.client.force_authenticate(user=user, token=_FakeAuthToken(step_up=False))

        token = self._enroll_new_secret()
        response = self.client.post(
            reverse("2fa-verify-setup"), {"token": token}, format="json"
        )

        assert response.status_code == 403
        assert response.data["code"] == "step_up_required"
        user.refresh_from_db()
        assert user.two_factor_enabled is True

    def test_replacing_authenticator_allowed_with_step_up(self):
        user = self._user(two_factor_enabled=True)
        self.client.force_authenticate(user=user, token=_FakeAuthToken(step_up=True))

        token = self._enroll_new_secret()
        response = self.client.post(
            reverse("2fa-verify-setup"), {"token": token}, format="json"
        )

        assert response.status_code == 200
        assert response.data["code"] == "mfa_enabled"
        user.refresh_from_db()
        assert user.two_factor_enabled is True
        # A replaced authenticator rotates the token version, invalidating
        # every session minted before the swap.
        assert user.auth_token_version >= 1

    def test_step_up_endpoint_issues_short_lived_token(self, monkeypatch):
        user = self._user()
        self.client.force_authenticate(user=user, token=_FakeAuthToken(step_up=False))

        def _use_case():
            stub = Mock()
            stub.execute.return_value = "step-up-token"
            return stub

        monkeypatch.setattr(
            "interface.identity.views.security.get_step_up_access_use_case",
            _use_case,
        )

        response = self.client.post(
            reverse("step-up"), {"password": "StrongPass1"}, format="json"
        )

        assert response.status_code == 200
        assert response.data["code"] == "step_up_granted"
        assert response.data["data"]["access"] == "step-up-token"
        assert response.data["data"]["expires_in"] == 300

    def test_step_up_endpoint_rejects_invalid_password(self, monkeypatch):
        from application.identity.errors import InvalidCredentialsError

        user = self._user()
        self.client.force_authenticate(user=user, token=_FakeAuthToken(step_up=False))

        def _use_case():
            stub = Mock()
            stub.execute.side_effect = InvalidCredentialsError("Invalid credentials")
            return stub

        monkeypatch.setattr(
            "interface.identity.views.security.get_step_up_access_use_case",
            _use_case,
        )

        response = self.client.post(
            reverse("step-up"), {"password": "WrongPass1"}, format="json"
        )

        assert response.status_code == 400
        assert response.data["code"] == "invalid_credentials"
