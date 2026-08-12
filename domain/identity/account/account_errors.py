"""Account-domain errors."""

from domain.identity.shared import DomainError


class AccountCannotBeActivated(DomainError):
    """Raised when an unverified account is moved into an activated state."""


class AccountTransitionNotAllowed(DomainError):
    """Raised when an account attempts a lifecycle transition the status
    transition table does not define.

    The table is the single source of truth for legal transitions, so this
    error is what makes illegal transitions impossible by construction.
    """


class AccountMustBeRestoredBeforeActivation(DomainError):
    """Raised when activate() is called on a suspended account.

    Suspension carries an admin restriction that activation must not silently
    lift; the account must go through restore() so the correct lifecycle event
    is recorded and the token version is rotated.
    """


class AccountMustBeUnlockedBeforeActivation(DomainError):
    """Raised when activate() is called on a locked account.

    A lock is a restriction that activation must not silently lift; the
    account must go through unlock() so the correct lifecycle event is
    recorded and the token version is rotated.
    """


class AccountSuspended(DomainError):
    """Raised when a suspended account attempts a restricted action."""


class AccountTemporarilyLocked(DomainError):
    """Raised when a temporarily locked account attempts a restricted action."""
