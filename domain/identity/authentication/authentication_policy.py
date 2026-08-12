"""Pure authentication eligibility policy."""

from dataclasses import dataclass

from domain.identity.account import AccountSuspended, AccountTemporarilyLocked
from domain.identity.account.account_status_policy import AccountStatus
from domain.identity.shared import DomainError

from .authentication_errors import AccountEmailUnverified, AuthenticationNotAllowed

# Stable failure codes returned by evaluate_authentication_eligibility() so
# callers can react to the specific reason an account may not authenticate
# without re-implementing the status rules themselves.
REASON_SUSPENDED = "suspended"
REASON_LOCKED = "locked"
REASON_INACTIVE = "inactive"
REASON_EMAIL_UNVERIFIED = "email_unverified"


@dataclass(frozen=True)
class AuthenticationEligibility:
    allowed: bool
    requires_mfa: bool = False
    # Specific, stable failure code when ``allowed`` is False (one of
    # REASON_SUSPENDED / REASON_LOCKED / REASON_INACTIVE); None when allowed.
    reason: str | None = None


def evaluate_authentication_eligibility(account) -> AuthenticationEligibility:
    """Query whether ``account`` may authenticate.

    Single source of truth for "can this account authenticate": the status
    rules live only in ensure_authentication_allowed(), and this function
    merely translates the specific DomainError it raises into a stable reason
    code so callers can distinguish e.g. suspended from locked from inactive.
    """
    try:
        ensure_authentication_allowed(account)
    except AccountEmailUnverified:
        return AuthenticationEligibility(allowed=False, reason=REASON_EMAIL_UNVERIFIED)
    except AccountSuspended:
        return AuthenticationEligibility(allowed=False, reason=REASON_SUSPENDED)
    except AccountTemporarilyLocked:
        return AuthenticationEligibility(allowed=False, reason=REASON_LOCKED)
    except AuthenticationNotAllowed:
        return AuthenticationEligibility(allowed=False, reason=REASON_INACTIVE)
    except DomainError:
        # Defensive fail-closed: any future domain error added to
        # ensure_authentication_allowed() that we do not recognize still
        # denies authentication.
        return AuthenticationEligibility(allowed=False, reason=REASON_INACTIVE)
    return AuthenticationEligibility(
        allowed=True,
        requires_mfa=bool(account.two_factor_enabled),
    )


def ensure_authentication_allowed(account) -> None:
    if account.status in {
        AccountStatus.SUSPENDED,
        AccountStatus.SUSPENDED_PENDING_VERIFICATION,
    }:
        raise AccountSuspended("Account is suspended")
    if account.status in {
        AccountStatus.LOCKED,
        AccountStatus.LOCKED_PENDING_VERIFICATION,
    }:
        raise AccountTemporarilyLocked("Account is temporarily locked")
    if account.status is AccountStatus.PENDING_VERIFICATION:
        raise AccountEmailUnverified("Account email is not verified")
    if (
        account.status is not AccountStatus.ACTIVE
        or not account.is_active
        or not account.is_verified
    ):
        raise AuthenticationNotAllowed("Account is not allowed to authenticate")
