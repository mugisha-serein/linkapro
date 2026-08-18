import base64
import time
from urllib.parse import parse_qs, urlparse

import jwt as pyjwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from domain.identity.account import AccountRole
from domain.identity.oauth import OAuthProvider
from infrastructure.identity.google_oauth_adapter import (
    GoogleOAuthAdapter,
    GoogleOAuthAdapterError,
)


class _Response:
    def __init__(self, ok, payload):
        self.ok = ok
        self._payload = payload

    def json(self):
        return self._payload


def _b64u(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _jwk_dict(public_key) -> dict:
    numbers = public_key.public_numbers()
    e_bytes = numbers.e.to_bytes((numbers.e.bit_length() + 7) // 8, "big")
    n_bytes = numbers.n.to_bytes((numbers.n.bit_length() + 7) // 8, "big")
    return {
        "kty": "RSA",
        "use": "sig",
        "alg": "RS256",
        "kid": "test-key-1",
        "e": _b64u(e_bytes),
        "n": _b64u(n_bytes),
    }


@pytest.fixture(scope="module")
def rsa_keypair():
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return private_key, private_key.public_key()


@pytest.fixture(autouse=True)
def _reset_jwks_cache():
    GoogleOAuthAdapter._jwks_cache = {"fetched_at": 0.0, "keys": None}
    yield
    GoogleOAuthAdapter._jwks_cache = {"fetched_at": 0.0, "keys": None}


def _signed_token(private_key, *, kid="test-key-1", **overrides) -> str:
    now = int(time.time())
    claims = {
        "iss": "https://accounts.google.com",
        "aud": "expected-client-id",
        "sub": "google-123",
        "exp": now + 3600,
        "iat": now,
        "nonce": "nonce-123",
    }
    claims.update(overrides)
    return pyjwt.encode(
        claims,
        private_key,
        algorithm="RS256",
        headers={"kid": kid},
    )


def _jwks_response(public_key):
    return _Response(True, {"keys": [_jwk_dict(public_key)]})


def _userinfo_response():
    return _Response(
        True,
        {
            "sub": "google-123",
            "email": "USER@Example.COM ",
            "email_verified": True,
            "given_name": "OAuth",
            "family_name": "Tester",
        },
    )


@pytest.mark.django_db
class TestGoogleOAuthAdapter:
    def test_build_auth_url_requires_https_in_production(self, settings):
        settings.DEBUG = False
        settings.GOOGLE_CLIENT_ID = "client-id"
        settings.GOOGLE_REDIRECT_URI = "http://localhost:8000/callback"

        adapter = GoogleOAuthAdapter()
        with pytest.raises(GoogleOAuthAdapterError, match="HTTPS"):
            adapter.build_auth_url()

    def test_build_auth_url_includes_state_and_nonce(self, settings):
        settings.DEBUG = True
        settings.GOOGLE_CLIENT_ID = "client-id"
        settings.GOOGLE_REDIRECT_URI = "https://api.example.com/oauth/callback"

        url = GoogleOAuthAdapter().build_auth_url(
            state="state-value", nonce="nonce-value"
        )
        query = parse_qs(urlparse(url).query)
        assert query["state"] == ["state-value"]
        assert query["nonce"] == ["nonce-value"]

    def test_exchange_code_rejects_audience_mismatch(
        self, settings, monkeypatch, rsa_keypair, _reset_jwks_cache
    ):
        settings.GOOGLE_CLIENT_ID = "expected-client-id"
        settings.GOOGLE_CLIENT_SECRET = "secret"
        settings.GOOGLE_REDIRECT_URI = "https://api.example.com/oauth/callback"

        private_key, public_key = rsa_keypair
        adapter = GoogleOAuthAdapter()
        token = _signed_token(private_key, aud="wrong-client-id")

        def fake_post(*args, **kwargs):
            return _Response(
                True,
                {"access_token": "access", "id_token": token, "expires_in": 3600},
            )

        def fake_get(url, *args, **kwargs):
            assert url == adapter.JWKS_URL
            return _jwks_response(public_key)

        monkeypatch.setattr(
            "infrastructure.identity.google_oauth_adapter.requests.post", fake_post
        )
        monkeypatch.setattr(
            "infrastructure.identity.google_oauth_adapter.requests.get", fake_get
        )

        with pytest.raises(GoogleOAuthAdapterError, match="audience mismatch"):
            adapter.exchange_code("oauth-code", nonce="nonce-123")

    def test_exchange_code_rejects_issuer_mismatch(
        self, settings, monkeypatch, rsa_keypair
    ):
        settings.GOOGLE_CLIENT_ID = "expected-client-id"
        settings.GOOGLE_CLIENT_SECRET = "secret"
        settings.GOOGLE_REDIRECT_URI = "https://api.example.com/oauth/callback"

        private_key, public_key = rsa_keypair
        adapter = GoogleOAuthAdapter()
        token = _signed_token(private_key, iss="malicious-issuer")

        def fake_post(*args, **kwargs):
            return _Response(
                True,
                {"access_token": "access", "id_token": token, "expires_in": 3600},
            )

        def fake_get(url, *args, **kwargs):
            assert url == adapter.JWKS_URL
            return _jwks_response(public_key)

        monkeypatch.setattr(
            "infrastructure.identity.google_oauth_adapter.requests.post", fake_post
        )
        monkeypatch.setattr(
            "infrastructure.identity.google_oauth_adapter.requests.get", fake_get
        )

        with pytest.raises(GoogleOAuthAdapterError, match="issuer mismatch"):
            adapter.exchange_code("oauth-code", nonce="nonce-123")

    def test_exchange_code_rejects_expired_id_token(
        self, settings, monkeypatch, rsa_keypair
    ):
        settings.GOOGLE_CLIENT_ID = "expected-client-id"
        settings.GOOGLE_CLIENT_SECRET = "secret"
        settings.GOOGLE_REDIRECT_URI = "https://api.example.com/oauth/callback"

        private_key, public_key = rsa_keypair
        adapter = GoogleOAuthAdapter()
        token = _signed_token(private_key, exp=int(time.time()) - 60)

        def fake_post(*args, **kwargs):
            return _Response(
                True,
                {"access_token": "access", "id_token": token, "expires_in": 3600},
            )

        def fake_get(url, *args, **kwargs):
            return _jwks_response(public_key)

        monkeypatch.setattr(
            "infrastructure.identity.google_oauth_adapter.requests.post", fake_post
        )
        monkeypatch.setattr(
            "infrastructure.identity.google_oauth_adapter.requests.get", fake_get
        )

        with pytest.raises(GoogleOAuthAdapterError, match="is expired"):
            adapter.exchange_code("oauth-code", nonce="nonce-123")

    def test_exchange_code_rejects_nonce_mismatch(
        self, settings, monkeypatch, rsa_keypair
    ):
        settings.GOOGLE_CLIENT_ID = "expected-client-id"
        settings.GOOGLE_CLIENT_SECRET = "secret"
        settings.GOOGLE_REDIRECT_URI = "https://api.example.com/oauth/callback"

        private_key, public_key = rsa_keypair
        adapter = GoogleOAuthAdapter()
        token = _signed_token(private_key, nonce="attacker-nonce")

        def fake_post(*args, **kwargs):
            return _Response(
                True,
                {"access_token": "access", "id_token": token, "expires_in": 3600},
            )

        def fake_get(url, *args, **kwargs):
            return _jwks_response(public_key)

        monkeypatch.setattr(
            "infrastructure.identity.google_oauth_adapter.requests.post", fake_post
        )
        monkeypatch.setattr(
            "infrastructure.identity.google_oauth_adapter.requests.get", fake_get
        )

        with pytest.raises(GoogleOAuthAdapterError, match="nonce mismatch"):
            adapter.exchange_code("oauth-code", nonce="expected-nonce")

    def test_exchange_code_fails_closed_when_nonce_absent(
        self, settings, monkeypatch, rsa_keypair
    ):
        settings.GOOGLE_CLIENT_ID = "expected-client-id"
        settings.GOOGLE_CLIENT_SECRET = "secret"
        settings.GOOGLE_REDIRECT_URI = "https://api.example.com/oauth/callback"

        private_key, public_key = rsa_keypair
        adapter = GoogleOAuthAdapter()
        token = _signed_token(private_key)

        def fake_post(*args, **kwargs):
            return _Response(
                True,
                {"access_token": "access", "id_token": token, "expires_in": 3600},
            )

        def fake_get(url, *args, **kwargs):
            return _jwks_response(public_key)

        monkeypatch.setattr(
            "infrastructure.identity.google_oauth_adapter.requests.post", fake_post
        )
        monkeypatch.setattr(
            "infrastructure.identity.google_oauth_adapter.requests.get", fake_get
        )

        with pytest.raises(GoogleOAuthAdapterError, match="nonce mismatch"):
            adapter.exchange_code("oauth-code", nonce=None)

    def test_exchange_code_rejects_wrong_algorithm(self, settings, monkeypatch):
        settings.GOOGLE_CLIENT_ID = "expected-client-id"
        settings.GOOGLE_CLIENT_SECRET = "secret"
        settings.GOOGLE_REDIRECT_URI = "https://api.example.com/oauth/callback"

        adapter = GoogleOAuthAdapter()
        token = pyjwt.encode(
            {"sub": "google-123"},
            "a-symmetric-secret-that-is-long-enough-for-sha256",
            algorithm="HS256",
            headers={"kid": "test-key-1"},
        )

        def fake_post(*args, **kwargs):
            return _Response(
                True,
                {"access_token": "access", "id_token": token, "expires_in": 3600},
            )

        def fake_get(*args, **kwargs):
            raise AssertionError("JWKS should not be fetched for a non-RS256 token")

        monkeypatch.setattr(
            "infrastructure.identity.google_oauth_adapter.requests.post", fake_post
        )
        monkeypatch.setattr(
            "infrastructure.identity.google_oauth_adapter.requests.get", fake_get
        )

        with pytest.raises(GoogleOAuthAdapterError, match="algorithm"):
            adapter.exchange_code("oauth-code", nonce="nonce-123")

    def test_exchange_code_rejects_unknown_signing_key(
        self, settings, monkeypatch, rsa_keypair
    ):
        settings.GOOGLE_CLIENT_ID = "expected-client-id"
        settings.GOOGLE_CLIENT_SECRET = "secret"
        settings.GOOGLE_REDIRECT_URI = "https://api.example.com/oauth/callback"

        private_key, public_key = rsa_keypair
        adapter = GoogleOAuthAdapter()
        token = _signed_token(private_key, kid="unknown-kid")

        def fake_post(*args, **kwargs):
            return _Response(
                True,
                {"access_token": "access", "id_token": token, "expires_in": 3600},
            )

        def fake_get(url, *args, **kwargs):
            return _jwks_response(public_key)

        monkeypatch.setattr(
            "infrastructure.identity.google_oauth_adapter.requests.post", fake_post
        )
        monkeypatch.setattr(
            "infrastructure.identity.google_oauth_adapter.requests.get", fake_get
        )

        with pytest.raises(GoogleOAuthAdapterError, match="signing key not found"):
            adapter.exchange_code("oauth-code", nonce="nonce-123")

    def test_exchange_code_successfully_validates_id_token(
        self, settings, monkeypatch, rsa_keypair
    ):
        settings.GOOGLE_CLIENT_ID = "expected-client-id"
        settings.GOOGLE_CLIENT_SECRET = "secret"
        settings.GOOGLE_REDIRECT_URI = "https://api.example.com/oauth/callback"

        private_key, public_key = rsa_keypair
        adapter = GoogleOAuthAdapter()
        token = _signed_token(private_key)

        def fake_post(*args, **kwargs):
            return _Response(
                True,
                {"access_token": "access", "id_token": token, "expires_in": 3600},
            )

        def fake_get(url, *args, **kwargs):
            assert url == adapter.JWKS_URL
            return _jwks_response(public_key)

        monkeypatch.setattr(
            "infrastructure.identity.google_oauth_adapter.requests.post", fake_post
        )
        monkeypatch.setattr(
            "infrastructure.identity.google_oauth_adapter.requests.get", fake_get
        )

        data = adapter.exchange_code("oauth-code", nonce="nonce-123")
        assert data["access_token"] == "access"

    def test_jwks_is_cached_after_first_fetch(self, settings, monkeypatch, rsa_keypair):
        settings.GOOGLE_CLIENT_ID = "expected-client-id"
        settings.GOOGLE_CLIENT_SECRET = "secret"
        settings.GOOGLE_REDIRECT_URI = "https://api.example.com/oauth/callback"

        private_key, public_key = rsa_keypair
        adapter = GoogleOAuthAdapter()
        token = _signed_token(private_key)
        fetches = []

        def fake_post(*args, **kwargs):
            return _Response(
                True,
                {"access_token": "access", "id_token": token, "expires_in": 3600},
            )

        def fake_get(url, *args, **kwargs):
            fetches.append(url)
            return _jwks_response(public_key)

        monkeypatch.setattr(
            "infrastructure.identity.google_oauth_adapter.requests.post", fake_post
        )
        monkeypatch.setattr(
            "infrastructure.identity.google_oauth_adapter.requests.get", fake_get
        )

        adapter.exchange_code("oauth-code", nonce="nonce-123")
        adapter.exchange_code("oauth-code", nonce="nonce-123")
        assert fetches.count(adapter.JWKS_URL) == 1

    def test_build_login_command_returns_typed_normalized_identity(
        self, settings, monkeypatch, rsa_keypair
    ):
        settings.GOOGLE_CLIENT_ID = "expected-client-id"
        settings.GOOGLE_CLIENT_SECRET = "secret"
        settings.GOOGLE_REDIRECT_URI = "https://api.example.com/oauth/callback"

        private_key, public_key = rsa_keypair
        adapter = GoogleOAuthAdapter()
        token = _signed_token(private_key)

        def fake_post(*args, **kwargs):
            return _Response(
                True,
                {
                    "access_token": "access",
                    "refresh_token": "refresh",
                    "id_token": token,
                    "expires_in": 3600,
                },
            )

        def fake_get(url, *args, **kwargs):
            if url == adapter.JWKS_URL:
                return _jwks_response(public_key)
            return _userinfo_response()

        monkeypatch.setattr(
            "infrastructure.identity.google_oauth_adapter.requests.post", fake_post
        )
        monkeypatch.setattr(
            "infrastructure.identity.google_oauth_adapter.requests.get", fake_get
        )

        command = adapter.build_login_command(
            "oauth-code",
            signup_role=AccountRole.PLANNER,
            nonce="nonce-123",
        )

        assert command.identity.provider is OAuthProvider.GOOGLE
        assert command.identity.provider_user_id == "google-123"
        assert str(command.identity.email) == "user@example.com"
        assert command.identity.first_name == "OAuth"
        assert command.identity.last_name == "Tester"
        assert command.identity.email_verified is True
        assert command.signup_role is AccountRole.PLANNER

    def test_get_user_info_rejects_unverified_email(self, monkeypatch):
        adapter = GoogleOAuthAdapter()

        def fake_get(*args, **kwargs):
            return _Response(
                True,
                {
                    "sub": "google-123",
                    "email": "user@example.com",
                    "email_verified": False,
                },
            )

        monkeypatch.setattr(
            "infrastructure.identity.google_oauth_adapter.requests.get", fake_get
        )

        with pytest.raises(GoogleOAuthAdapterError, match="not verified"):
            adapter.get_user_info("access")

    def test_get_user_info_rejects_missing_email_verified_claim(self, monkeypatch):
        adapter = GoogleOAuthAdapter()

        def fake_get(*args, **kwargs):
            return _Response(
                True,
                {
                    "sub": "google-123",
                    "email": "user@example.com",
                },
            )

        monkeypatch.setattr(
            "infrastructure.identity.google_oauth_adapter.requests.get", fake_get
        )

        # Fail closed: an absent email_verified claim is not treated as verified.
        with pytest.raises(GoogleOAuthAdapterError, match="not verified"):
            adapter.get_user_info("access")

    def test_to_login_command_rejects_missing_email_verified_claim(self):
        adapter = GoogleOAuthAdapter()

        with pytest.raises(GoogleOAuthAdapterError, match="not verified"):
            adapter._to_login_command(
                user_data={
                    "google_id": "google-123",
                    "email": "user@example.com",
                },
                token_data={"access_token": "access", "expires_in": 3600},
                signup_role=AccountRole.PLANNER,
            )
