"""Authentication-domain errors."""

from domain.identity.shared import DomainError


class AuthenticationError(DomainError):
    """Base class for authentication failures."""


class AuthenticationNotAllowed(AuthenticationError):
    """Raised when account state disallows authentication."""


class AccountEmailUnverified(AuthenticationNotAllowed):
    """Raised when the account is otherwise usable but its email is unverified.

    Distinct from ``AuthenticationNotAllowed`` so callers can tell the login
    page to route the user to the verify/resend-verification flow instead of a
    generic credentials failure.
    """
