import base64
import hmac
import time
from datetime import timedelta
from typing import ClassVar
from urllib.parse import urlencode

import jwt as pyjwt
import requests
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from django.conf import settings
from django.utils import timezone

from application.identity.oauth import GoogleLoginCommand, ProviderIdentity
from domain.identity.account import AccountRole
from domain.identity.credentials import Email
from domain.identity.oauth import OAuthAccessToken, OAuthProvider, OAuthRefreshToken


class GoogleOAuthAdapterError(Exception):
    pass


def _b64int(value: str) -> int:
    padded = value + "=" * (-len(value) % 4)
    return int.from_bytes(base64.urlsafe_b64decode(padded), "big")


def _jwk_to_public_key(jwk: dict) -> bytes:
    """Convert a Google JWKS RSA key into a PEM SubjectPublicKeyInfo blob."""
    public_key = rsa.RSAPublicNumbers(
        e=_b64int(jwk["e"]),
        n=_b64int(jwk["n"]),
    ).public_key()
    return public_key.public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo)


class GoogleOAuthAdapter:
    AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
    TOKEN_URL = "https://oauth2.googleapis.com/token"
    JWKS_URL = "https://www.googleapis.com/oauth2/v3/certs"
    USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"
    VALID_ISSUERS: ClassVar[set[str]] = {
        "accounts.google.com",
        "https://accounts.google.com",
    }
    _JWKS_TTL_SECONDS: ClassVar[int] = 300
    _jwks_cache: ClassVar[dict] = {"fetched_at": 0.0, "keys": None}

    def build_auth_url(self, state: str | None = None, nonce: str | None = None) -> str:
        client_id = settings.GOOGLE_CLIENT_ID
        redirect_uri = settings.GOOGLE_REDIRECT_URI
        if not client_id or not redirect_uri:
            raise GoogleOAuthAdapterError("Google OAuth is not configured")
        if redirect_uri.rstrip("/") == self.AUTH_URL.rstrip("/"):
            raise GoogleOAuthAdapterError(
                "GOOGLE_REDIRECT_URI must be your backend callback URL, not Google's authorization URL"
            )
        self._enforce_https_in_production(redirect_uri, "GOOGLE_REDIRECT_URI")

        params = {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": "openid email profile",
            "access_type": "offline",
            "prompt": "consent",
        }
        if state:
            params["state"] = state
        if nonce:
            params["nonce"] = nonce
        return f"{self.AUTH_URL}?{urlencode(params)}"

    def exchange_code(self, code: str, *, nonce: str | None = None) -> dict:
        if not settings.GOOGLE_CLIENT_SECRET:
            raise GoogleOAuthAdapterError("Google OAuth is not configured")

        payload = {
            "code": code,
            "client_id": settings.GOOGLE_CLIENT_ID,
            "client_secret": settings.GOOGLE_CLIENT_SECRET,
            "redirect_uri": settings.GOOGLE_REDIRECT_URI,
            "grant_type": "authorization_code",
        }

        try:
            response = requests.post(self.TOKEN_URL, data=payload, timeout=10)
        except requests.RequestException as exc:
            raise GoogleOAuthAdapterError(
                "Failed to reach Google token endpoint"
            ) from exc

        if not response.ok:
            raise GoogleOAuthAdapterError("Google token exchange failed")

        data = response.json()
        if "access_token" not in data:
            raise GoogleOAuthAdapterError("Google token response missing access_token")
        id_token = data.get("id_token")
        if not id_token:
            raise GoogleOAuthAdapterError("Google token response missing id_token")
        self._validate_id_token(id_token, nonce=nonce)
        return data

    def build_login_command(
        self,
        code: str,
        *,
        signup_role: AccountRole,
        nonce: str | None = None,
    ) -> GoogleLoginCommand:
        token_data = self.exchange_code(code, nonce=nonce)
        user_data = self.get_user_info(token_data["access_token"])
        return self._to_login_command(
            user_data=user_data,
            token_data=token_data,
            signup_role=signup_role,
        )

    def get_user_info(self, access_token: str) -> dict:
        headers = {"Authorization": f"Bearer {access_token}"}
        try:
            response = requests.get(self.USERINFO_URL, headers=headers, timeout=10)
        except requests.RequestException as exc:
            raise GoogleOAuthAdapterError(
                "Failed to reach Google userinfo endpoint"
            ) from exc

        if not response.ok:
            raise GoogleOAuthAdapterError("Google userinfo request failed")

        data = response.json()
        google_id = data.get("sub")
        email = data.get("email")
        if not google_id or not email:
            raise GoogleOAuthAdapterError(
                "Google userinfo missing required identity fields"
            )
        email_verified = data.get("email_verified")
        if email_verified is not True:
            # Fail closed: a missing or falsy email_verified claim must never be
            # treated as proof of ownership. Google always sends this claim with
            # the email scope; its absence or falseness ends the flow here.
            raise GoogleOAuthAdapterError("Google email is not verified")

        return {
            "google_id": google_id,
            "email": email,
            "name": data.get("name", ""),
            "given_name": data.get("given_name", ""),
            "family_name": data.get("family_name", ""),
            "picture": data.get("picture", ""),
            "email_verified": email_verified,
        }

    @staticmethod
    def _to_login_command(
        *,
        user_data: dict,
        token_data: dict,
        signup_role: AccountRole,
    ) -> GoogleLoginCommand:
        google_id = str(user_data.get("google_id") or "").strip()
        email = Email(str(user_data.get("email") or "").strip().lower())
        if not google_id:
            raise GoogleOAuthAdapterError(
                "Google userinfo missing required identity fields"
            )
        if user_data.get("email_verified") is not True:
            # Fail closed even when _to_login_command is invoked directly with
            # hand-built userinfo; only an explicit True claim is trusted.
            raise GoogleOAuthAdapterError("Google email is not verified")

        access_token_raw = str(token_data.get("access_token") or "")
        if not access_token_raw:
            raise GoogleOAuthAdapterError("Google token response missing access_token")

        expires_in = int(token_data.get("expires_in") or 3600)
        first_name, last_name = GoogleOAuthAdapter._split_name(user_data)
        return GoogleLoginCommand(
            identity=ProviderIdentity(
                provider=OAuthProvider.GOOGLE,
                provider_user_id=google_id,
                email=email,
                first_name=first_name,
                last_name=last_name,
                email_verified=user_data["email_verified"],
            ),
            access_token=OAuthAccessToken(access_token_raw),
            refresh_token=(
                OAuthRefreshToken(str(token_data["refresh_token"]))
                if token_data.get("refresh_token")
                else None
            ),
            expires_at=timezone.now() + timedelta(seconds=expires_in),
            signup_role=signup_role,
        )

    @staticmethod
    def _split_name(user_data: dict) -> tuple[str, str]:
        first_name = str(user_data.get("given_name") or "").strip()
        last_name = str(user_data.get("family_name") or "").strip()
        if first_name:
            return first_name, last_name or "User"

        full_name = str(user_data.get("name") or "").strip()
        if full_name:
            parts = full_name.split(maxsplit=1)
            if len(parts) == 1:
                return parts[0], "User"
            return parts[0], parts[1]

        return "Google", "User"

    @classmethod
    def _jwks(cls) -> list[dict]:
        """Return Google's current signing keys, cached briefly in-process."""
        now = time.monotonic()
        cached = cls._jwks_cache
        if (
            cached["keys"] is not None
            and now - cached["fetched_at"] < cls._JWKS_TTL_SECONDS
        ):
            return cached["keys"]
        try:
            response = requests.get(cls.JWKS_URL, timeout=10)
        except requests.RequestException as exc:
            raise GoogleOAuthAdapterError(
                "Failed to reach Google JWKS endpoint"
            ) from exc
        if not response.ok:
            raise GoogleOAuthAdapterError("Google JWKS request failed")
        keys = (response.json() or {}).get("keys") or []
        if not keys:
            raise GoogleOAuthAdapterError("Google JWKS response missing keys")
        cls._jwks_cache = {"fetched_at": time.monotonic(), "keys": keys}
        return keys

    def _validate_id_token(self, id_token: str, *, nonce: str | None) -> dict:
        """Verify the Google id_token locally against Google's JWKS.

        Checks (all fail closed): RS256 signature against a key from Google's
        published JWKS, ``exp``, ``aud`` == our client id, ``iss`` in the
        Google issuer set, ``azp`` when present, and the OpenID ``nonce``
        bound to this authorization attempt (replay/CSRF protection).
        """
        try:
            header = pyjwt.get_unverified_header(id_token)
        except pyjwt.InvalidTokenError as exc:
            raise GoogleOAuthAdapterError("Google id_token is malformed") from exc

        if header.get("alg") != "RS256":
            raise GoogleOAuthAdapterError("Google id_token algorithm is not RS256")

        kid = header.get("kid")
        signing_key = next(
            (key for key in self._jwks() if key.get("kid") == kid),
            None,
        )
        if signing_key is None:
            raise GoogleOAuthAdapterError("Google id_token signing key not found")

        try:
            claims = pyjwt.decode(
                id_token,
                _jwk_to_public_key(signing_key),
                algorithms=["RS256"],
                audience=settings.GOOGLE_CLIENT_ID,
                options={"require": ["exp", "aud", "sub"]},
            )
        except pyjwt.InvalidAudienceError as exc:
            raise GoogleOAuthAdapterError("Google id_token audience mismatch") from exc
        except pyjwt.ExpiredSignatureError as exc:
            raise GoogleOAuthAdapterError("Google id_token is expired") from exc
        except pyjwt.InvalidTokenError as exc:
            raise GoogleOAuthAdapterError("Google id_token validation failed") from exc

        if claims.get("iss") not in self.VALID_ISSUERS:
            raise GoogleOAuthAdapterError("Google id_token issuer mismatch")

        azp = claims.get("azp")
        if azp and azp != settings.GOOGLE_CLIENT_ID:
            raise GoogleOAuthAdapterError("Google id_token audience mismatch")

        token_nonce = claims.get("nonce")
        if (
            not nonce
            or not token_nonce
            or not hmac.compare_digest(str(token_nonce), str(nonce))
        ):
            raise GoogleOAuthAdapterError("Google id_token nonce mismatch")

        return claims

    @staticmethod
    def _enforce_https_in_production(url: str, field_name: str) -> None:
        if not settings.DEBUG and not url.lower().startswith("https://"):
            raise GoogleOAuthAdapterError(f"{field_name} must use HTTPS in production")
