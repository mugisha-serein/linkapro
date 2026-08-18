"""Authenticator-domain errors."""

from domain.identity.shared import DomainError


class AuthenticatorError(DomainError):
    """Base class for authenticator errors."""


class AuthenticatorAlreadyExists(AuthenticatorError):
    """Raised when registering a second singleton authenticator of a type
    that only supports one instance per user (password, TOTP)."""


class AuthenticatorNotFound(AuthenticatorError):
    """Raised when an authenticator is missing."""


class AuthenticatorDisabled(AuthenticatorError):
    """Raised when a disabled authenticator is used for verification."""
