"""Wire-level authentication status vocabulary.

``AuthenticationStatus`` is the closed set of statuses that identity login
flows return and that the HTTP boundary maps onto HTTP responses. It lives in
its own module so producers (use cases) and consumers (views) can import it
without depending on the session-issuer implementation.
"""

from enum import Enum


class AuthenticationStatus(str, Enum):
    AUTHENTICATED = "authenticated"
    MFA_REQUIRED = "mfa_required"
    INVALID_CREDENTIALS = "invalid_credentials"
    USER_NOT_FOUND = "user_not_found"
    PASSWORD_MISMATCH = "password_mismatch"
    INACTIVE = "inactive"
    EMAIL_VERIFICATION_REQUIRED = "email_verification_required"
    SOCIAL_LOGIN_ONLY = "social_login_only"
    INVALID_TEMP_TOKEN = "invalid_temp_token"
    INVALID_MFA_CODE = "invalid_mfa_code"
    LOCKED = "locked"


__all__ = ["AuthenticationStatus"]
