"""Account status transitions — the single source of truth for lifecycle rules.

Extracted from the ``User`` aggregate (T1) and now driven by one explicit
transition table (T2): ``_TRANSITIONS`` maps every legal ``(from_status,
action)`` pair to its target status, and ``AccountStatusPolicy.transition()``
is the *only* route through which a status may change. Any pair missing from
the table raises ``AccountTransitionNotAllowed``, so illegal transitions are
impossible by construction — the copy-pasted mutator branches that let S1 slip
through simply no longer exist.

Only two rules live outside the table, because they guard the *verification
dimension* rather than the status mapping:

- ``ensure_can_activate()`` — activation sources must be verified and must not
  be suspended/locked (raises the dedicated restore/unlock errors).
- the restore/unlock lift — a restriction lifted before email verification
  returns the account to ``PENDING_VERIFICATION`` (guarded by
  ``ensure_account_can_be_activated`` otherwise).
"""

from enum import Enum

from .account_errors import (
    AccountCannotBeActivated,
    AccountMustBeRestoredBeforeActivation,
    AccountMustBeUnlockedBeforeActivation,
    AccountTransitionNotAllowed,
)
from .account_rules import ensure_account_can_be_activated


class AccountStatus(str, Enum):
    PENDING_VERIFICATION = "pending_verification"
    ACTIVE = "active"
    DEACTIVATED = "deactivated"
    DEACTIVATED_PENDING_VERIFICATION = "deactivated_pending_verification"
    SUSPENDED = "suspended"
    SUSPENDED_PENDING_VERIFICATION = "suspended_pending_verification"
    LOCKED = "locked"
    LOCKED_PENDING_VERIFICATION = "locked_pending_verification"


class AccountAction(str, Enum):
    VERIFY = "verify"
    DEACTIVATE = "deactivate"
    ACTIVATE = "activate"
    SUSPEND = "suspend"
    RESTORE = "restore"
    LOCK = "lock"
    UNLOCK = "unlock"
    CHANGE_EMAIL = "change_email"


# Statuses that count as "active" (may be used, may authenticate after the
# remaining checks). Note PENDING_VERIFICATION is active-but-unverified.
_ACTIVE_STATUSES = frozenset(
    {
        AccountStatus.ACTIVE,
        AccountStatus.PENDING_VERIFICATION,
    }
)

# Statuses whose email address has been verified. The *_PENDING_VERIFICATION
# variants are the unverified counterparts of DEACTIVATED/SUSPENDED/LOCKED.
_VERIFIED_STATUSES = frozenset(
    {
        AccountStatus.ACTIVE,
        AccountStatus.DEACTIVATED,
        AccountStatus.SUSPENDED,
        AccountStatus.LOCKED,
    }
)

# Accounts restricted (suspended/locked) before they ever verified their
# email. restore()/unlock() return these to PENDING_VERIFICATION rather than
# ACTIVE; they must still verify before they may authenticate.
_RESTRICTED_PENDING_STATUSES = frozenset(
    {
        AccountStatus.SUSPENDED_PENDING_VERIFICATION,
        AccountStatus.LOCKED_PENDING_VERIFICATION,
    }
)

# The single transition table. Every legal (from_status, action) pair maps to
# its target status; anything not listed here is rejected by transition().
# The *_PENDING_VERIFICATION variants encode the unverified dimension, so the
# table is fully determined by the from-status — no separate is_verified
# branch is needed inside the table itself.
_TRANSITIONS: dict[AccountAction, dict[AccountStatus, AccountStatus]] = {
    AccountAction.VERIFY: {
        # Email verification satisfies the "verified" dimension only. An
        # admin restriction is never auto-lifted by a user clicking a
        # verification link: each unverified status flips to its verified
        # counterpart. (DEACTIVATED_PENDING_VERIFICATION used to fall through
        # to ACTIVE via a .get() default — a deactivation bypass of the same
        # class as S1; the table makes it DEACTIVATED.)
        AccountStatus.PENDING_VERIFICATION: AccountStatus.ACTIVE,
        AccountStatus.DEACTIVATED_PENDING_VERIFICATION: AccountStatus.DEACTIVATED,
        AccountStatus.SUSPENDED_PENDING_VERIFICATION: AccountStatus.SUSPENDED,
        AccountStatus.LOCKED_PENDING_VERIFICATION: AccountStatus.LOCKED,
    },
    AccountAction.DEACTIVATE: {
        AccountStatus.ACTIVE: AccountStatus.DEACTIVATED,
        AccountStatus.PENDING_VERIFICATION: AccountStatus.DEACTIVATED_PENDING_VERIFICATION,
        AccountStatus.SUSPENDED: AccountStatus.DEACTIVATED,
        AccountStatus.SUSPENDED_PENDING_VERIFICATION: AccountStatus.DEACTIVATED_PENDING_VERIFICATION,
        AccountStatus.LOCKED: AccountStatus.DEACTIVATED,
        AccountStatus.LOCKED_PENDING_VERIFICATION: AccountStatus.DEACTIVATED_PENDING_VERIFICATION,
    },
    AccountAction.ACTIVATE: {
        # Only the non-active sources activate() may promote. Suspended/locked
        # accounts are absent on purpose: ensure_can_activate() rejects them
        # with the dedicated restore()/unlock() errors, and the verification
        # requirement is enforced by the same guard.
        AccountStatus.PENDING_VERIFICATION: AccountStatus.ACTIVE,
        AccountStatus.DEACTIVATED: AccountStatus.ACTIVE,
        AccountStatus.DEACTIVATED_PENDING_VERIFICATION: AccountStatus.ACTIVE,
    },
    AccountAction.SUSPEND: {
        # Suspension is a restriction, not an activation: an account that has
        # not yet verified its email must still be suspendable (e.g. spam
        # signups), and the unverified flag is preserved.
        AccountStatus.ACTIVE: AccountStatus.SUSPENDED,
        AccountStatus.PENDING_VERIFICATION: AccountStatus.SUSPENDED_PENDING_VERIFICATION,
        AccountStatus.DEACTIVATED: AccountStatus.SUSPENDED,
        AccountStatus.DEACTIVATED_PENDING_VERIFICATION: AccountStatus.SUSPENDED_PENDING_VERIFICATION,
        AccountStatus.LOCKED: AccountStatus.SUSPENDED,
        AccountStatus.LOCKED_PENDING_VERIFICATION: AccountStatus.SUSPENDED_PENDING_VERIFICATION,
    },
    AccountAction.RESTORE: {
        # A restriction lifted before email verification returns the account
        # to the pending state; verified restricted/deactivated accounts
        # restore to ACTIVE. Unverified non-restricted sources
        # (PENDING_VERIFICATION, DEACTIVATED_PENDING_VERIFICATION) are absent
        # and rejected by the guard in _after_restriction_lift().
        AccountStatus.SUSPENDED: AccountStatus.ACTIVE,
        AccountStatus.SUSPENDED_PENDING_VERIFICATION: AccountStatus.PENDING_VERIFICATION,
        AccountStatus.LOCKED: AccountStatus.ACTIVE,
        AccountStatus.LOCKED_PENDING_VERIFICATION: AccountStatus.PENDING_VERIFICATION,
        AccountStatus.DEACTIVATED: AccountStatus.ACTIVE,
    },
    AccountAction.LOCK: {
        # See SUSPEND: locking is a restriction and must not require prior
        # email verification.
        AccountStatus.ACTIVE: AccountStatus.LOCKED,
        AccountStatus.PENDING_VERIFICATION: AccountStatus.LOCKED_PENDING_VERIFICATION,
        AccountStatus.DEACTIVATED: AccountStatus.LOCKED,
        AccountStatus.DEACTIVATED_PENDING_VERIFICATION: AccountStatus.LOCKED_PENDING_VERIFICATION,
        AccountStatus.SUSPENDED: AccountStatus.LOCKED,
        AccountStatus.SUSPENDED_PENDING_VERIFICATION: AccountStatus.LOCKED_PENDING_VERIFICATION,
    },
    AccountAction.UNLOCK: {
        # See RESTORE.
        AccountStatus.LOCKED: AccountStatus.ACTIVE,
        AccountStatus.LOCKED_PENDING_VERIFICATION: AccountStatus.PENDING_VERIFICATION,
        AccountStatus.SUSPENDED: AccountStatus.ACTIVE,
        AccountStatus.SUSPENDED_PENDING_VERIFICATION: AccountStatus.PENDING_VERIFICATION,
        AccountStatus.DEACTIVATED: AccountStatus.ACTIVE,
    },
    AccountAction.CHANGE_EMAIL: {
        # Changing the email address drops the verified dimension — the new
        # address must be re-verified before the account may authenticate.
        # Already-unverified statuses map to themselves: only the identifier
        # changed, there is no further unverified state to drop into. The
        # table covers every status so the aggregate's change_email() can
        # always route through it.
        AccountStatus.ACTIVE: AccountStatus.PENDING_VERIFICATION,
        AccountStatus.PENDING_VERIFICATION: AccountStatus.PENDING_VERIFICATION,
        AccountStatus.DEACTIVATED: AccountStatus.DEACTIVATED_PENDING_VERIFICATION,
        AccountStatus.DEACTIVATED_PENDING_VERIFICATION: AccountStatus.DEACTIVATED_PENDING_VERIFICATION,
        AccountStatus.SUSPENDED: AccountStatus.SUSPENDED_PENDING_VERIFICATION,
        AccountStatus.SUSPENDED_PENDING_VERIFICATION: AccountStatus.SUSPENDED_PENDING_VERIFICATION,
        AccountStatus.LOCKED: AccountStatus.LOCKED_PENDING_VERIFICATION,
        AccountStatus.LOCKED_PENDING_VERIFICATION: AccountStatus.LOCKED_PENDING_VERIFICATION,
    },
}

# The only statuses from which activate() may move an account to ACTIVE —
# derived from the table itself so the guard and the table cannot drift apart.
# Suspended and locked accounts are excluded by construction.
_ACTIVATION_SOURCE_STATUSES = frozenset(_TRANSITIONS[AccountAction.ACTIVATE])


class AccountStatusPolicy:
    """Pure rules for how an account may move between lifecycle statuses."""

    @staticmethod
    def from_legacy_flags(*, is_active: bool, is_verified: bool) -> AccountStatus:
        """Derive a status from the legacy ``is_active``/``is_verified`` flags
        used by persistence/rehydration paths that predate the status enum."""
        if is_active and is_verified:
            return AccountStatus.ACTIVE
        if is_active and not is_verified:
            return AccountStatus.PENDING_VERIFICATION
        if not is_active and is_verified:
            return AccountStatus.DEACTIVATED
        return AccountStatus.DEACTIVATED_PENDING_VERIFICATION

    @staticmethod
    def is_active(status: AccountStatus | str) -> bool:
        return AccountStatus(status) in _ACTIVE_STATUSES

    @staticmethod
    def is_verified(status: AccountStatus | str) -> bool:
        return AccountStatus(status) in _VERIFIED_STATUSES

    @classmethod
    def transition(
        cls,
        *,
        status: AccountStatus | str,
        action: AccountAction | str,
    ) -> AccountStatus:
        """Route a single ``(from_status, action)`` pair through the table.

        This is the one and only place an account status may change. Any pair
        missing from ``_TRANSITIONS`` raises ``AccountTransitionNotAllowed``,
        so illegal transitions are impossible by construction.
        """
        status = AccountStatus(status)
        action = AccountAction(action)
        transitions = _TRANSITIONS.get(action)
        if transitions is None or status not in transitions:
            raise AccountTransitionNotAllowed(
                f"Account transition '{action.value}' from '{status.value}' is not allowed"
            )
        return transitions[status]

    @classmethod
    def ensure_can_activate(
        cls, *, status: AccountStatus | str, is_verified: bool
    ) -> None:
        """Explicit source-status guard for ``User.activate()``.

        Suspended and locked accounts raise a dedicated error that tells the
        caller to use restore()/unlock() instead; any status added in the
        future that is not an explicit activation source is rejected rather
        than silently promoted (fail-closed).
        """
        status = AccountStatus(status)
        if status in {
            AccountStatus.SUSPENDED,
            AccountStatus.SUSPENDED_PENDING_VERIFICATION,
        }:
            raise AccountMustBeRestoredBeforeActivation(
                "Suspended accounts must be restored before they can be activated"
            )
        if status in {
            AccountStatus.LOCKED,
            AccountStatus.LOCKED_PENDING_VERIFICATION,
        }:
            raise AccountMustBeUnlockedBeforeActivation(
                "Locked accounts must be unlocked before they can be activated"
            )
        if status not in _ACTIVATION_SOURCE_STATUSES:
            raise AccountCannotBeActivated(
                "Account cannot be activated from its current status"
            )
        ensure_account_can_be_activated(is_verified=is_verified)

    @staticmethod
    def next_status_after_verification(status: AccountStatus | str) -> AccountStatus:
        """Status after email verification (see the VERIFY table)."""
        return AccountStatusPolicy.transition(
            status=status, action=AccountAction.VERIFY
        )

    @staticmethod
    def next_status_after_deactivation(*, status: AccountStatus | str) -> AccountStatus:
        return AccountStatusPolicy.transition(
            status=status, action=AccountAction.DEACTIVATE
        )

    @staticmethod
    def next_status_after_activation(*, status: AccountStatus | str) -> AccountStatus:
        return AccountStatusPolicy.transition(
            status=status, action=AccountAction.ACTIVATE
        )

    @staticmethod
    def next_status_after_suspension(*, status: AccountStatus | str) -> AccountStatus:
        return AccountStatusPolicy.transition(
            status=status, action=AccountAction.SUSPEND
        )

    @staticmethod
    def next_status_after_lock(*, status: AccountStatus | str) -> AccountStatus:
        return AccountStatusPolicy.transition(status=status, action=AccountAction.LOCK)

    @staticmethod
    def next_status_after_restore(
        *, status: AccountStatus | str, is_verified: bool
    ) -> AccountStatus:
        return AccountStatusPolicy._after_restriction_lift(
            status=status,
            is_verified=is_verified,
            action=AccountAction.RESTORE,
        )

    @staticmethod
    def next_status_after_unlock(
        *, status: AccountStatus | str, is_verified: bool
    ) -> AccountStatus:
        return AccountStatusPolicy._after_restriction_lift(
            status=status,
            is_verified=is_verified,
            action=AccountAction.UNLOCK,
        )

    @staticmethod
    def next_status_after_email_change(*, status: AccountStatus | str) -> AccountStatus:
        """Status after the account's email identifier changes.

        The change drops the verified dimension (the new address must be
        re-verified); unverified statuses are unchanged. See the
        CHANGE_EMAIL table.
        """
        return AccountStatusPolicy.transition(
            status=status,
            action=AccountAction.CHANGE_EMAIL,
        )

    @staticmethod
    def _after_restriction_lift(
        *,
        status: AccountStatus | str,
        is_verified: bool,
        action: AccountAction,
    ) -> AccountStatus:
        # A restriction lifted before email verification returns the account
        # to the pending state (table-driven); lifting a restriction on an
        # unverified, non-restricted account is impossible, and every legal
        # verified lift is also table-driven.
        status = AccountStatus(status)
        if status not in _RESTRICTED_PENDING_STATUSES:
            ensure_account_can_be_activated(is_verified=is_verified)
        return AccountStatusPolicy.transition(status=status, action=action)
