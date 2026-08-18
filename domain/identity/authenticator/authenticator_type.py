"""Authenticator types — the authentication methods a user may register."""

from enum import Enum


class AuthenticatorType(str, Enum):
    PASSWORD = "password"
    TOTP = "totp"
    RECOVERY_CODE = "recovery_code"
    OAUTH = "oauth"
