import logging
from copy import deepcopy
from dataclasses import dataclass
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.conf import settings as django_settings
from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse
from rest_framework.test import APIClient

from application.identity.oauth import GoogleLoginCommand, ProviderIdentity
from domain.identity.account import AccountRole
from domain.identity.credentials import Email
from domain.identity.oauth import OAuthAccessToken, OAuthProvider, OAuthRefreshToken
from domain.shared.utils import utc_now


@dataclass
class _UseCaseResult:
    requires_2fa: bool
    temp_token: str | None = None
    access: str | None = None
    refresh_token: str | None = None
    refresh: str | None = None
    bootstrap_user: dict | None = None


class _AdapterStub:
    def __init__(self, auth_url="https://accounts.google.com/fake-auth"):
        self._auth_url = auth_url
        self.command = None

    def build_auth_url(self, state=None, nonce=None):
        return self._auth_url

    def build_login_command(self, code, *, signup_role, nonce=None):
        self.command = GoogleLoginCommand(
            identity=ProviderIdentity(
                provider=OAuthProvider.GOOGLE,
                provider_user_id="google-123",
                email=Email("oauth@example.com"),
                first_name="OAuth",
                last_name="User",
                email_verified=True,
            ),
            access_token=OAuthAccessToken("google_access"),
            refresh_token=OAuthRefreshToken("google_refresh"),
            expires_at=utc_now() + timedelta(seconds=3600),
            signup_role=signup_role,
        )
        return self.command


class _GoogleLoginUseCaseStub:
    def __init__(self, result):
        self._result = result
        self.command = None

    def execute(self, command):
        self.command = command
        return self._result


class _GoogleLoginUseCaseRaisingStub:
    def __init__(self, exc):
        self._exc = exc
        self.command = None

    def execute(self, command):
        self.command = command
        raise self._exc


class _PendingLinkStoreStub:
    def __init__(self):
        self.saved = None

    def save(self, link):
        self.saved = link

    def get(self, grant):
        return None

    def take(self, grant):
        return None

    def consume(self, grant):
        pass


class _ConfirmLinkUseCaseStub:
    def __init__(self, result=None, exc=None):
        self._result = result
        self._exc = exc
        self.last_command = None

    def execute(self, command):
        self.last_command = command
        if self._exc:
            raise self._exc
        return self._result


def _oauth_throttle_config(rate: str) -> dict:
    config = deepcopy(django_settings.REST_FRAMEWORK)
    config["DEFAULT_THROTTLE_RATES"] = {
        **config.get("DEFAULT_THROTTLE_RATES", {}),
        "google_oauth_ip": rate,
    }
    return config


@pytest.mark.django_db
class TestGoogleOAuthViews:
    @pytest.fixture(autouse=True)
    def setup(self):
        self.client = APIClient()

    def test_google_login_redirects_to_google_auth(self, monkeypatch):
        from interface.identity.views import mfa as google_mfa_views

        monkeypatch.setattr(
            google_mfa_views,
            "get_google_oauth_adapter",
            lambda: _AdapterStub(auth_url="https://accounts.google.com/fake-auth"),
        )

        response = self.client.get(reverse("google-login"), {"role": "planner"})
        assert response.status_code == 302
        assert response.url == "https://accounts.google.com/fake-auth"

    def test_google_login_requires_role(self, settings):
        settings.DEBUG = True
        settings.FRONTEND_URL = "http://localhost:3000"
        response = self.client.get(reverse("google-login"))
        assert response.status_code == 302
        assert "reason=invalid_role" in response.url

    def test_google_login_is_ip_throttled(self, monkeypatch, settings):
        from interface.identity.views import mfa as google_mfa_views

        cache.clear()
        settings.DEBUG = True
        settings.FRONTEND_URL = "http://localhost:3000"
        monkeypatch.setattr(
            google_mfa_views,
            "get_google_oauth_adapter",
            lambda: _AdapterStub(auth_url="https://accounts.google.com/fake-auth"),
        )

        with override_settings(REST_FRAMEWORK=_oauth_throttle_config("1/min")):
            first_response = self.client.get(
                reverse("google-login"),
                {"role": "planner"},
                REMOTE_ADDR="198.51.100.10",
            )
            second_response = self.client.get(
                reverse("google-login"),
                {"role": "planner"},
                REMOTE_ADDR="198.51.100.10",
            )

        assert first_response.status_code == 302
        assert first_response.url == "https://accounts.google.com/fake-auth"
        assert second_response.status_code == 429
        assert second_response.data["code"] == "login_rate_limited"

    def test_google_callback_missing_code_redirects_error(self, settings):
        settings.DEBUG = True
        settings.FRONTEND_URL = "http://localhost:3000"
        response = self.client.get(reverse("google-callback"))
        assert response.status_code == 302
        assert response.url == "http://localhost:3000/auth/error?reason=missing_code"
        assert response["Cache-Control"] == "no-store"
        assert response["Pragma"] == "no-cache"
        assert response.cookies["refresh_token"].value == ""

    def test_google_callback_is_ip_throttled(self, settings):
        cache.clear()
        settings.DEBUG = True
        settings.FRONTEND_URL = "http://localhost:3000"

        with override_settings(REST_FRAMEWORK=_oauth_throttle_config("1/min")):
            first_response = self.client.get(
                reverse("google-callback"), REMOTE_ADDR="198.51.100.11"
            )
            second_response = self.client.get(
                reverse("google-callback"), REMOTE_ADDR="198.51.100.11"
            )

        assert first_response.status_code == 302
        assert (
            first_response.url == "http://localhost:3000/auth/error?reason=missing_code"
        )
        assert second_response.status_code == 429
        assert second_response.data["code"] == "login_rate_limited"

    def test_google_callback_redirects_to_2fa_when_required(
        self, monkeypatch, settings
    ):
        from interface.identity.views import mfa as google_mfa_views

        settings.DEBUG = True
        settings.FRONTEND_URL = "http://localhost:3000"
        use_case = _GoogleLoginUseCaseStub(
            _UseCaseResult(requires_2fa=True, temp_token="temp-abc")
        )
        adapter = _AdapterStub()
        monkeypatch.setattr(
            google_mfa_views, "get_google_oauth_adapter", lambda: adapter
        )
        monkeypatch.setattr(
            google_mfa_views,
            "get_google_login_use_case",
            lambda: use_case,
        )
        monkeypatch.setattr(
            google_mfa_views,
            "consume_oauth_state",
            lambda state, nonce: SimpleNamespace(role="planner", nonce="nonce-123"),
        )

        response = self.client.get(
            reverse("google-callback"), {"code": "oauth-code", "state": "state"}
        )
        assert response.status_code == 302
        assert response.url == "http://localhost:3000/auth/2fa"
        assert "temp_token" not in response.url
        assert "access=" not in response.url
        assert "user=" not in response.url
        assert response.cookies["mfa_temp_token"].value == "temp-abc"
        assert response.cookies["mfa_temp_token"]["httponly"] is True
        assert response.cookies["refresh_token"].value == ""
        assert response["Cache-Control"] == "no-store"
        assert response["Pragma"] == "no-cache"
        assert use_case.command is adapter.command
        assert use_case.command.signup_role is AccountRole.PLANNER

    def test_google_callback_requires_2fa_without_temp_token_fails_closed(
        self, monkeypatch, settings, caplog
    ):
        from interface.identity.views import mfa as google_mfa_views

        settings.DEBUG = True
        settings.FRONTEND_URL = "http://localhost:3000"
        monkeypatch.setattr(
            google_mfa_views, "get_google_oauth_adapter", lambda: _AdapterStub()
        )
        monkeypatch.setattr(
            google_mfa_views,
            "get_google_login_use_case",
            lambda: _GoogleLoginUseCaseStub(_UseCaseResult(requires_2fa=True)),
        )
        monkeypatch.setattr(
            google_mfa_views,
            "consume_oauth_state",
            lambda state, nonce: SimpleNamespace(role="planner", nonce="nonce-123"),
        )

        with caplog.at_level(logging.ERROR):
            response = self.client.get(
                reverse("google-callback"), {"code": "oauth-code", "state": "state"}
            )
        assert response.status_code == 302
        assert response.url == "http://localhost:3000/auth/error?reason=oauth_failed"
        assert response.cookies["mfa_temp_token"].value == ""
        assert response["Cache-Control"] == "no-store"

        records = [
            r for r in caplog.records if r.message == "mfa_required_without_temp_token"
        ]
        assert len(records) == 1
        record = records[0]
        assert record.client_ip_hash
        assert record.signup_role == "planner"

    def test_google_callback_redirects_success_with_refresh_cookie_only(
        self, monkeypatch, settings
    ):
        from interface.identity.views import mfa as google_mfa_views

        settings.DEBUG = True
        settings.FRONTEND_URL = "http://localhost:3000"
        monkeypatch.setattr(
            google_mfa_views, "get_google_oauth_adapter", lambda: _AdapterStub()
        )
        monkeypatch.setattr(
            google_mfa_views,
            "get_google_login_use_case",
            lambda: _GoogleLoginUseCaseStub(
                _UseCaseResult(
                    requires_2fa=False,
                    access="access-token",
                    refresh_token="refresh-token",
                    bootstrap_user={
                        "id": "user-123",
                        "email": "oauth@example.com",
                        "first_name": "OAuth",
                        "last_name": "User",
                        "role": "planner",
                        "display_name": "OAuth User",
                        "avatar": None,
                        "is_active": True,
                        "is_verified": True,
                        "is_authenticated": True,
                        "two_factor_enabled": False,
                        "has_password": False,
                        "requires_password_setup": True,
                        "onboarding_complete": False,
                        "created_at": "2026-05-28T00:00:00.000Z",
                        "last_login": None,
                    },
                )
            ),
        )
        monkeypatch.setattr(
            google_mfa_views,
            "consume_oauth_state",
            lambda state, nonce: SimpleNamespace(role="planner", nonce="nonce-123"),
        )

        response = self.client.get(
            reverse("google-callback"), {"code": "oauth-code", "state": "state"}
        )
        assert response.status_code == 302
        assert response.url == "http://localhost:3000/auth/success"
        assert "access" not in response.url
        assert "user" not in response.url
        assert "OAuth" not in response.url
        assert "refresh_token" in response.cookies
        assert response.cookies["refresh_token"].value == "refresh-token"
        assert response.cookies["refresh_token"]["httponly"] is True
        assert response["Cache-Control"] == "no-store"
        assert response["Pragma"] == "no-cache"

    def test_google_callback_persists_pending_link_when_confirmation_required(
        self, monkeypatch, settings
    ):
        from application.identity.errors import OAuthAccountLinkRequiresConfirmation
        from interface.identity.views import mfa as google_mfa_views

        settings.DEBUG = True
        settings.FRONTEND_URL = "http://localhost:3000"
        adapter = _AdapterStub()
        store = _PendingLinkStoreStub()
        use_case = _GoogleLoginUseCaseRaisingStub(
            OAuthAccountLinkRequiresConfirmation("requires password confirmation")
        )
        monkeypatch.setattr(
            google_mfa_views, "get_google_oauth_adapter", lambda: adapter
        )
        monkeypatch.setattr(
            google_mfa_views, "get_google_login_use_case", lambda: use_case
        )
        monkeypatch.setattr(
            google_mfa_views, "get_pending_oauth_link_store", lambda: store
        )
        monkeypatch.setattr(
            google_mfa_views,
            "consume_oauth_state",
            lambda state, nonce: SimpleNamespace(role="planner", nonce="nonce-123"),
        )

        response = self.client.get(
            reverse("google-callback"), {"code": "oauth-code", "state": "state"}
        )

        assert response.status_code == 302
        assert response.url == "http://localhost:3000/auth/confirm-google-link"
        assert store.saved is not None
        assert store.saved.command is adapter.command
        assert store.saved.command.step_up_password_verified is False
        assert response.cookies["oauth_pending_link"].value == store.saved.grant
        assert response.cookies["oauth_pending_link"]["httponly"] is True
        assert response["Cache-Control"] == "no-store"
        assert response["Pragma"] == "no-cache"

    def test_google_callback_pending_link_persist_failure_redirects_error(
        self, monkeypatch, settings
    ):
        from application.identity.errors import OAuthAccountLinkRequiresConfirmation
        from interface.identity.views import mfa as google_mfa_views

        settings.DEBUG = True
        settings.FRONTEND_URL = "http://localhost:3000"
        use_case = _GoogleLoginUseCaseRaisingStub(
            OAuthAccountLinkRequiresConfirmation("requires password confirmation")
        )

        def _failing_store():
            raise RuntimeError("cache down")

        monkeypatch.setattr(
            google_mfa_views, "get_google_oauth_adapter", lambda: _AdapterStub()
        )
        monkeypatch.setattr(
            google_mfa_views, "get_google_login_use_case", lambda: use_case
        )
        monkeypatch.setattr(
            google_mfa_views, "get_pending_oauth_link_store", _failing_store
        )
        monkeypatch.setattr(
            google_mfa_views,
            "consume_oauth_state",
            lambda state, nonce: SimpleNamespace(role="planner", nonce="nonce-123"),
        )

        response = self.client.get(
            reverse("google-callback"), {"code": "oauth-code", "state": "state"}
        )

        assert response.status_code == 302
        assert (
            response.url
            == "http://localhost:3000/auth/error?reason=oauth_step_up_required"
        )
        assert "oauth_pending_link" not in response.cookies

    def test_google_callback_unverified_account_redirects_to_verification(
        self, monkeypatch, settings, caplog
    ):
        from application.identity.errors import EmailVerificationRequiredError
        from interface.identity.views import mfa as google_mfa_views

        settings.DEBUG = True
        settings.FRONTEND_URL = "http://localhost:3000"
        use_case = _GoogleLoginUseCaseRaisingStub(
            EmailVerificationRequiredError(
                "Authentication failed: email_verification_required"
            )
        )
        monkeypatch.setattr(
            google_mfa_views, "get_google_oauth_adapter", lambda: _AdapterStub()
        )
        monkeypatch.setattr(
            google_mfa_views, "get_google_login_use_case", lambda: use_case
        )
        monkeypatch.setattr(
            google_mfa_views,
            "consume_oauth_state",
            lambda state, nonce: SimpleNamespace(role="planner", nonce="nonce-123"),
        )

        with caplog.at_level(logging.INFO):
            response = self.client.get(
                reverse("google-callback"), {"code": "oauth-code", "state": "state"}
            )

        assert response.status_code == 302
        assert (
            response.url
            == "http://localhost:3000/auth/error?reason=email_verification_required"
        )
        assert response["Cache-Control"] == "no-store"
        assert response["Pragma"] == "no-cache"
        assert response.cookies["refresh_token"].value == ""
        assert "oauth_pending_link" not in response.cookies

        records = [
            r
            for r in caplog.records
            if r.message == "google_oauth_email_verification_required"
        ]
        assert len(records) == 1
        assert records[0].signup_role == "planner"

    def test_google_callback_cross_account_relink_still_redirects_error(
        self, monkeypatch, settings
    ):
        from application.identity.errors import OAuthRelinkRequiresStepUp
        from interface.identity.views import mfa as google_mfa_views

        settings.DEBUG = True
        settings.FRONTEND_URL = "http://localhost:3000"
        store = _PendingLinkStoreStub()
        use_case = _GoogleLoginUseCaseRaisingStub(
            OAuthRelinkRequiresStepUp("requires step-up")
        )
        monkeypatch.setattr(
            google_mfa_views, "get_google_oauth_adapter", lambda: _AdapterStub()
        )
        monkeypatch.setattr(
            google_mfa_views, "get_google_login_use_case", lambda: use_case
        )
        monkeypatch.setattr(
            google_mfa_views, "get_pending_oauth_link_store", lambda: store
        )
        monkeypatch.setattr(
            google_mfa_views,
            "consume_oauth_state",
            lambda state, nonce: SimpleNamespace(role="planner", nonce="nonce-123"),
        )

        response = self.client.get(
            reverse("google-callback"), {"code": "oauth-code", "state": "state"}
        )

        assert response.status_code == 302
        assert (
            response.url
            == "http://localhost:3000/auth/error?reason=oauth_step_up_required"
        )
        assert store.saved is None
        assert "oauth_pending_link" not in response.cookies

    def test_confirm_oauth_link_completes_login(self, monkeypatch, settings):
        from interface.identity.views import mfa as google_mfa_views

        settings.DEBUG = True
        settings.FRONTEND_URL = "http://localhost:3000"
        use_case = _ConfirmLinkUseCaseStub(
            _UseCaseResult(
                requires_2fa=False,
                access="access-token",
                refresh_token="refresh-token",
                bootstrap_user={"id": "user-123", "email": "oauth@example.com"},
            )
        )
        monkeypatch.setattr(
            google_mfa_views, "get_confirm_oauth_link_use_case", lambda: use_case
        )

        response = self.client.post(
            reverse("google-confirm-link"),
            {"grant": "grant-123", "password": "CorrectPass1!"},
        )

        assert response.status_code == 200
        assert response.data["code"] == "google_link_confirmed"
        assert response.data["data"]["access"] == "access-token"
        assert response.cookies["refresh_token"].value == "refresh-token"
        assert response.cookies["oauth_pending_link"].value == ""
        assert use_case.last_command.grant == "grant-123"

    def test_confirm_oauth_link_reads_grant_from_cookie(self, monkeypatch, settings):
        from interface.identity.views import mfa as google_mfa_views

        settings.DEBUG = True
        settings.FRONTEND_URL = "http://localhost:3000"
        use_case = _ConfirmLinkUseCaseStub(
            _UseCaseResult(requires_2fa=False, access="access", refresh_token="refresh")
        )
        monkeypatch.setattr(
            google_mfa_views, "get_confirm_oauth_link_use_case", lambda: use_case
        )
        self.client.cookies["oauth_pending_link"] = "cookie-grant"

        response = self.client.post(
            reverse("google-confirm-link"), {"password": "CorrectPass1!"}
        )

        assert response.status_code == 200
        assert use_case.last_command.grant == "cookie-grant"
        assert use_case.last_command.password.value == "CorrectPass1!"

    def test_confirm_oauth_link_wrong_password_is_401(self, monkeypatch, settings):
        from application.identity.errors import InvalidCredentialsError
        from interface.identity.views import mfa as google_mfa_views

        settings.DEBUG = True
        settings.FRONTEND_URL = "http://localhost:3000"
        use_case = _ConfirmLinkUseCaseStub(
            exc=InvalidCredentialsError("Invalid credentials")
        )
        monkeypatch.setattr(
            google_mfa_views, "get_confirm_oauth_link_use_case", lambda: use_case
        )

        response = self.client.post(
            reverse("google-confirm-link"),
            {"grant": "grant-123", "password": "WrongPass1!"},
        )

        assert response.status_code == 401
        assert response.data["code"] == "invalid_credentials"

    def test_confirm_oauth_link_unverified_account_is_401(self, monkeypatch, settings):
        """An unverified password account completing the confirm-link flow must
        get a clean email-verification response instead of an unhandled 500
        (the re-run Google login defers to the verification flow)."""
        from application.identity.errors import EmailVerificationRequiredError
        from interface.identity.views import mfa as google_mfa_views

        settings.DEBUG = True
        settings.FRONTEND_URL = "http://localhost:3000"
        use_case = _ConfirmLinkUseCaseStub(
            exc=EmailVerificationRequiredError("email verification required")
        )
        monkeypatch.setattr(
            google_mfa_views, "get_confirm_oauth_link_use_case", lambda: use_case
        )

        response = self.client.post(
            reverse("google-confirm-link"),
            {"grant": "grant-123", "password": "CorrectPass1!"},
        )

        assert response.status_code == 401
        assert response.data["code"] == "email_verification_required"
        # The grant was spent by the use case; clear it and never issue auth.
        assert response.cookies["oauth_pending_link"].value == ""
        assert response.cookies["refresh_token"].value == ""

    def test_confirm_oauth_link_expired_grant_is_401(self, monkeypatch, settings):
        from application.identity.errors import OAuthLinkGrantInvalidError
        from interface.identity.views import mfa as google_mfa_views

        settings.DEBUG = True
        settings.FRONTEND_URL = "http://localhost:3000"
        use_case = _ConfirmLinkUseCaseStub(exc=OAuthLinkGrantInvalidError("expired"))
        monkeypatch.setattr(
            google_mfa_views, "get_confirm_oauth_link_use_case", lambda: use_case
        )

        response = self.client.post(
            reverse("google-confirm-link"),
            {"grant": "stale-grant", "password": "CorrectPass1!"},
        )

        assert response.status_code == 401
        assert response.data["code"] == "oauth_link_expired"
        assert response.cookies["oauth_pending_link"].value == ""

    def test_confirm_oauth_link_requires_2fa(self, monkeypatch, settings):
        from interface.identity.views import mfa as google_mfa_views

        settings.DEBUG = True
        settings.FRONTEND_URL = "http://localhost:3000"
        use_case = _ConfirmLinkUseCaseStub(
            _UseCaseResult(requires_2fa=True, temp_token="temp-abc")
        )
        monkeypatch.setattr(
            google_mfa_views, "get_confirm_oauth_link_use_case", lambda: use_case
        )

        response = self.client.post(
            reverse("google-confirm-link"),
            {"grant": "grant-123", "password": "CorrectPass1!"},
        )

        assert response.status_code == 200
        assert response.data["code"] == "mfa_required"
        assert response.cookies["mfa_temp_token"].value == "temp-abc"
        assert response.cookies["oauth_pending_link"].value == ""

    def test_confirm_oauth_link_requires_2fa_without_temp_token_fails_closed(
        self, monkeypatch, settings
    ):
        from interface.identity.views import mfa as google_mfa_views

        settings.DEBUG = True
        settings.FRONTEND_URL = "http://localhost:3000"
        use_case = _ConfirmLinkUseCaseStub(_UseCaseResult(requires_2fa=True))
        monkeypatch.setattr(
            google_mfa_views, "get_confirm_oauth_link_use_case", lambda: use_case
        )

        response = self.client.post(
            reverse("google-confirm-link"),
            {"grant": "grant-123", "password": "CorrectPass1!"},
        )

        assert response.status_code == 500
        assert response.data["success"] is False
        assert response.data["code"] == "mfa_challenge_failed"
        assert "mfa_temp_token" not in response.cookies
        assert response.cookies["oauth_pending_link"].value == ""

    def test_confirm_oauth_link_is_ip_throttled(self, monkeypatch, settings):
        from interface.identity.views import mfa as google_mfa_views

        cache.clear()
        settings.DEBUG = True
        settings.FRONTEND_URL = "http://localhost:3000"
        use_case = _ConfirmLinkUseCaseStub(
            _UseCaseResult(requires_2fa=False, access="access", refresh_token="refresh")
        )
        monkeypatch.setattr(
            google_mfa_views, "get_confirm_oauth_link_use_case", lambda: use_case
        )

        with override_settings(REST_FRAMEWORK=_oauth_throttle_config("1/min")):
            first_response = self.client.post(
                reverse("google-confirm-link"),
                {"grant": "grant-123", "password": "CorrectPass1!"},
                REMOTE_ADDR="198.51.100.20",
            )
            second_response = self.client.post(
                reverse("google-confirm-link"),
                {"grant": "grant-123", "password": "CorrectPass1!"},
                REMOTE_ADDR="198.51.100.20",
            )

        assert first_response.status_code == 200
        assert second_response.status_code == 429
        assert second_response.data["code"] == "login_rate_limited"

    def test_google_callback_oauth_error_redirect_clears_cookies(self, settings):
        settings.DEBUG = True
        settings.FRONTEND_URL = "http://localhost:3000"

        response = self.client.get(
            reverse("google-callback"), {"error": "access_denied"}
        )

        assert response.status_code == 302
        assert response.url == "http://localhost:3000/auth/error?reason=access_denied"
        assert response["Cache-Control"] == "no-store"
        assert response["Pragma"] == "no-cache"
        assert response.cookies["refresh_token"].value == ""

    def test_google_callback_rejects_non_https_frontend_in_production(self, settings):
        settings.DEBUG = False
        settings.FRONTEND_URL = "http://localhost:3000"

        with pytest.raises(ValueError, match="HTTPS"):
            self.client.get(reverse("google-callback"), {"code": "oauth-code"})
