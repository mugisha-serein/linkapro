"""Identity authentication domain model."""

from .account_lockout_policy import AccountLockoutDecision, AccountLockoutPolicy
from .authentication_attempt import AuthenticationAttempt
from .authentication_errors import (
    AccountEmailUnverified,
    AuthenticationError,
    AuthenticationNotAllowed,
)
from .authentication_events import UserLoggedIn
from .authentication_policy import (
    REASON_EMAIL_UNVERIFIED,
    REASON_INACTIVE,
    REASON_LOCKED,
    REASON_SUSPENDED,
    AuthenticationEligibility,
    ensure_authentication_allowed,
    evaluate_authentication_eligibility,
)
from .failed_attempt_counter import FailedAttemptCounter

__all__ = [
    "REASON_EMAIL_UNVERIFIED",
    "REASON_INACTIVE",
    "REASON_LOCKED",
    "REASON_SUSPENDED",
    "AccountEmailUnverified",
    "AccountLockoutDecision",
    "AccountLockoutPolicy",
    "AuthenticationAttempt",
    "AuthenticationEligibility",
    "AuthenticationError",
    "AuthenticationNotAllowed",
    "FailedAttemptCounter",
    "UserLoggedIn",
    "ensure_authentication_allowed",
    "evaluate_authentication_eligibility",
]
