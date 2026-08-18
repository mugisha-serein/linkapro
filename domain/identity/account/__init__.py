"""Identity account domain model."""

# Import order is load-bearing: the leaf modules that other identity
# subdomains import from (AccountStatus, account errors, UserRole) MUST be
# bound before the User aggregate module loads. The aggregate imports the
# subdomains at module level (T1 removed its deferred method-body imports),
# and authorization/authentication import these names back from this package.
# Keep this block under isort: off so an automatic re-sort can't reintroduce
# the circular import (ruff will otherwise alphabetize `from .account import
# User` ahead of the leaf modules).
# isort: off
from .account_status_policy import AccountAction, AccountStatus, AccountStatusPolicy
from .account_errors import (
    AccountCannotBeActivated,
    AccountMustBeRestoredBeforeActivation,
    AccountMustBeUnlockedBeforeActivation,
    AccountSuspended,
    AccountTemporarilyLocked,
    AccountTransitionNotAllowed,
)
from .account_role import AccountRole, UserRole
from .person_name import PersonName
from .account_events import (
    UserActivated,
    UserDeactivated,
    UserEmailChanged,
    UserLocked,
    UserRegistered,
    UserRestored,
    UserSuspended,
    UserUnlocked,
    UserUsernameChanged,
)
from .account import User
# isort: on

__all__ = [
    "AccountAction",
    "AccountCannotBeActivated",
    "AccountMustBeRestoredBeforeActivation",
    "AccountMustBeUnlockedBeforeActivation",
    "AccountRole",
    "AccountStatus",
    "AccountStatusPolicy",
    "AccountSuspended",
    "AccountTemporarilyLocked",
    "AccountTransitionNotAllowed",
    "PersonName",
    "User",
    "UserActivated",
    "UserDeactivated",
    "UserEmailChanged",
    "UserLocked",
    "UserRegistered",
    "UserRestored",
    "UserRole",
    "UserSuspended",
    "UserUnlocked",
    "UserUsernameChanged",
]
