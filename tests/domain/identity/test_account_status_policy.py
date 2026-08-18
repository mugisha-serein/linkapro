"""Tests for the AccountStatusPolicy — the single source of truth for
account lifecycle transitions (extracted from the User aggregate in T1, and
now driven by one explicit transition table in T2)."""

from typing import ClassVar

import pytest

from domain.identity.account import (
    AccountAction,
    AccountCannotBeActivated,
    AccountMustBeRestoredBeforeActivation,
    AccountMustBeUnlockedBeforeActivation,
    AccountStatus,
    AccountStatusPolicy,
    AccountTransitionNotAllowed,
)

ALL_STATUSES = list(AccountStatus)
ALL_ACTIONS = list(AccountAction)

ACTIVE_STATUSES = {
    AccountStatus.ACTIVE,
    AccountStatus.PENDING_VERIFICATION,
}

VERIFIED_STATUSES = {
    AccountStatus.ACTIVE,
    AccountStatus.DEACTIVATED,
    AccountStatus.SUSPENDED,
    AccountStatus.LOCKED,
}


class TestFromLegacyFlags:
    @pytest.mark.parametrize(
        ("is_active", "is_verified", "expected"),
        [
            (True, True, AccountStatus.ACTIVE),
            (True, False, AccountStatus.PENDING_VERIFICATION),
            (False, True, AccountStatus.DEACTIVATED),
            (False, False, AccountStatus.DEACTIVATED_PENDING_VERIFICATION),
        ],
    )
    def test_derives_status_from_legacy_flags(self, is_active, is_verified, expected):
        assert (
            AccountStatusPolicy.from_legacy_flags(
                is_active=is_active,
                is_verified=is_verified,
            )
            is expected
        )


class TestIsActiveAndIsVerified:
    @pytest.mark.parametrize("status", ALL_STATUSES)
    def test_is_active_matches_active_statuses(self, status):
        assert AccountStatusPolicy.is_active(status) == (status in ACTIVE_STATUSES)

    @pytest.mark.parametrize("status", ALL_STATUSES)
    def test_is_verified_matches_verified_statuses(self, status):
        assert AccountStatusPolicy.is_verified(status) == (status in VERIFIED_STATUSES)

    def test_accepts_string_values(self):
        assert AccountStatusPolicy.is_active("pending_verification") is True
        assert AccountStatusPolicy.is_verified("suspended") is True
        assert AccountStatusPolicy.is_active("suspended") is False


class TestEnsureCanActivate:
    @pytest.mark.parametrize(
        ("status", "is_verified", "expected_error"),
        [
            # Only the three activation sources are allowed (and only when the
            # verification dimension permits activation).
            (AccountStatus.PENDING_VERIFICATION, True, None),
            (AccountStatus.DEACTIVATED, True, None),
            (AccountStatus.DEACTIVATED_PENDING_VERIFICATION, True, None),
            # Unverified accounts can never be activated.
            (AccountStatus.PENDING_VERIFICATION, False, AccountCannotBeActivated),
            (
                AccountStatus.DEACTIVATED_PENDING_VERIFICATION,
                False,
                AccountCannotBeActivated,
            ),
            # Suspended/locked accounts must go through restore()/unlock().
            (AccountStatus.SUSPENDED, True, AccountMustBeRestoredBeforeActivation),
            (
                AccountStatus.SUSPENDED_PENDING_VERIFICATION,
                False,
                AccountMustBeRestoredBeforeActivation,
            ),
            (AccountStatus.LOCKED, True, AccountMustBeUnlockedBeforeActivation),
            (
                AccountStatus.LOCKED_PENDING_VERIFICATION,
                False,
                AccountMustBeUnlockedBeforeActivation,
            ),
            # ACTIVE is not a source (activate() early-returns on it).
            (AccountStatus.ACTIVE, True, AccountCannotBeActivated),
        ],
    )
    def test_guard_rejects_every_non_activation_source(
        self, status, is_verified, expected_error
    ):
        if expected_error is None:
            AccountStatusPolicy.ensure_can_activate(
                status=status,
                is_verified=is_verified,
            )
            return
        with pytest.raises(expected_error):
            AccountStatusPolicy.ensure_can_activate(
                status=status,
                is_verified=is_verified,
            )


class TestTransitionTable:
    """The table is the single route through which statuses change; these
    tests pin its exact contents and prove anything else is impossible."""

    # action -> the exact from-statuses the table defines for it. Missing
    # pairs must raise AccountTransitionNotAllowed.
    EXPECTED_SOURCES: ClassVar[dict[AccountAction, set[AccountStatus]]] = {
        AccountAction.VERIFY: {
            AccountStatus.PENDING_VERIFICATION,
            AccountStatus.DEACTIVATED_PENDING_VERIFICATION,
            AccountStatus.SUSPENDED_PENDING_VERIFICATION,
            AccountStatus.LOCKED_PENDING_VERIFICATION,
        },
        AccountAction.DEACTIVATE: {
            AccountStatus.ACTIVE,
            AccountStatus.PENDING_VERIFICATION,
            AccountStatus.SUSPENDED,
            AccountStatus.SUSPENDED_PENDING_VERIFICATION,
            AccountStatus.LOCKED,
            AccountStatus.LOCKED_PENDING_VERIFICATION,
        },
        AccountAction.ACTIVATE: {
            AccountStatus.PENDING_VERIFICATION,
            AccountStatus.DEACTIVATED,
            AccountStatus.DEACTIVATED_PENDING_VERIFICATION,
        },
        AccountAction.SUSPEND: {
            AccountStatus.ACTIVE,
            AccountStatus.PENDING_VERIFICATION,
            AccountStatus.DEACTIVATED,
            AccountStatus.DEACTIVATED_PENDING_VERIFICATION,
            AccountStatus.LOCKED,
            AccountStatus.LOCKED_PENDING_VERIFICATION,
        },
        AccountAction.RESTORE: {
            AccountStatus.SUSPENDED,
            AccountStatus.SUSPENDED_PENDING_VERIFICATION,
            AccountStatus.LOCKED,
            AccountStatus.LOCKED_PENDING_VERIFICATION,
            AccountStatus.DEACTIVATED,
        },
        AccountAction.LOCK: {
            AccountStatus.ACTIVE,
            AccountStatus.PENDING_VERIFICATION,
            AccountStatus.DEACTIVATED,
            AccountStatus.DEACTIVATED_PENDING_VERIFICATION,
            AccountStatus.SUSPENDED,
            AccountStatus.SUSPENDED_PENDING_VERIFICATION,
        },
        AccountAction.UNLOCK: {
            AccountStatus.LOCKED,
            AccountStatus.LOCKED_PENDING_VERIFICATION,
            AccountStatus.SUSPENDED,
            AccountStatus.SUSPENDED_PENDING_VERIFICATION,
            AccountStatus.DEACTIVATED,
        },
        # Changing the email identifier drops the verified dimension, so every
        # status is a legal source (unverified ones map to themselves).
        AccountAction.CHANGE_EMAIL: set(ALL_STATUSES),
    }

    @pytest.mark.parametrize("action", ALL_ACTIONS)
    def test_table_covers_exactly_the_expected_sources(self, action):
        defined = {
            status
            for status in ALL_STATUSES
            if _try_transition(status, action) is not None
        }
        assert defined == self.EXPECTED_SOURCES[action]

    @pytest.mark.parametrize("action", ALL_ACTIONS)
    def test_every_undefined_pair_raises(self, action):
        for status in ALL_STATUSES:
            if status in self.EXPECTED_SOURCES[action]:
                assert (
                    AccountStatusPolicy.transition(status=status, action=action)
                    in ALL_STATUSES
                )
            else:
                with pytest.raises(AccountTransitionNotAllowed):
                    AccountStatusPolicy.transition(status=status, action=action)

    def test_transition_normalizes_strings(self):
        assert (
            AccountStatusPolicy.transition(status="active", action="deactivate")
            is AccountStatus.DEACTIVATED
        )
        assert (
            AccountStatusPolicy.transition(
                status="pending_verification", action="verify"
            )
            is AccountStatus.ACTIVE
        )

    def test_activation_sources_are_derived_from_the_table(self):
        # Public behavior the derived source set must reproduce: suspended and
        # locked accounts are never activation sources.
        for status in (
            AccountStatus.SUSPENDED,
            AccountStatus.SUSPENDED_PENDING_VERIFICATION,
            AccountStatus.LOCKED,
            AccountStatus.LOCKED_PENDING_VERIFICATION,
        ):
            assert _try_transition(status, AccountAction.ACTIVATE) is None


def _try_transition(status, action):
    """Return the target status if (status, action) is table-defined, else None."""
    try:
        return AccountStatusPolicy.transition(status=status, action=action)
    except AccountTransitionNotAllowed:
        return None


class TestNextStatusTransitions:
    """High-level conveniences must agree with the table they route through."""

    @pytest.mark.parametrize(
        ("status", "expected"),
        [
            (AccountStatus.PENDING_VERIFICATION, AccountStatus.ACTIVE),
            # Verification flips the verified dimension only: an
            # admin-deactivated account stays deactivated (this is the
            # fail-closed rule the table fixed — it used to jump to ACTIVE).
            (AccountStatus.DEACTIVATED_PENDING_VERIFICATION, AccountStatus.DEACTIVATED),
            (AccountStatus.SUSPENDED_PENDING_VERIFICATION, AccountStatus.SUSPENDED),
            (AccountStatus.LOCKED_PENDING_VERIFICATION, AccountStatus.LOCKED),
        ],
    )
    def test_next_status_after_verification(self, status, expected):
        assert AccountStatusPolicy.next_status_after_verification(status) is expected
        assert (
            AccountStatusPolicy.transition(status=status, action=AccountAction.VERIFY)
            is expected
        )

    @pytest.mark.parametrize(
        ("status", "expected"),
        [
            (AccountStatus.ACTIVE, AccountStatus.DEACTIVATED),
            (
                AccountStatus.PENDING_VERIFICATION,
                AccountStatus.DEACTIVATED_PENDING_VERIFICATION,
            ),
            (AccountStatus.SUSPENDED, AccountStatus.DEACTIVATED),
            (
                AccountStatus.SUSPENDED_PENDING_VERIFICATION,
                AccountStatus.DEACTIVATED_PENDING_VERIFICATION,
            ),
            (AccountStatus.LOCKED, AccountStatus.DEACTIVATED),
            (
                AccountStatus.LOCKED_PENDING_VERIFICATION,
                AccountStatus.DEACTIVATED_PENDING_VERIFICATION,
            ),
        ],
    )
    def test_next_status_after_deactivation(self, status, expected):
        assert (
            AccountStatusPolicy.next_status_after_deactivation(status=status)
            is expected
        )

    @pytest.mark.parametrize(
        ("status", "expected"),
        [
            (AccountStatus.ACTIVE, AccountStatus.SUSPENDED),
            (
                AccountStatus.PENDING_VERIFICATION,
                AccountStatus.SUSPENDED_PENDING_VERIFICATION,
            ),
            (AccountStatus.DEACTIVATED, AccountStatus.SUSPENDED),
            (
                AccountStatus.DEACTIVATED_PENDING_VERIFICATION,
                AccountStatus.SUSPENDED_PENDING_VERIFICATION,
            ),
            (AccountStatus.LOCKED, AccountStatus.SUSPENDED),
            (
                AccountStatus.LOCKED_PENDING_VERIFICATION,
                AccountStatus.SUSPENDED_PENDING_VERIFICATION,
            ),
        ],
    )
    def test_next_status_after_suspension(self, status, expected):
        assert (
            AccountStatusPolicy.next_status_after_suspension(status=status) is expected
        )

    @pytest.mark.parametrize(
        ("status", "expected"),
        [
            (AccountStatus.ACTIVE, AccountStatus.LOCKED),
            (
                AccountStatus.PENDING_VERIFICATION,
                AccountStatus.LOCKED_PENDING_VERIFICATION,
            ),
            (AccountStatus.DEACTIVATED, AccountStatus.LOCKED),
            (
                AccountStatus.DEACTIVATED_PENDING_VERIFICATION,
                AccountStatus.LOCKED_PENDING_VERIFICATION,
            ),
            (AccountStatus.SUSPENDED, AccountStatus.LOCKED),
            (
                AccountStatus.SUSPENDED_PENDING_VERIFICATION,
                AccountStatus.LOCKED_PENDING_VERIFICATION,
            ),
        ],
    )
    def test_next_status_after_lock(self, status, expected):
        assert AccountStatusPolicy.next_status_after_lock(status=status) is expected

    @pytest.mark.parametrize(
        ("status", "expected"),
        [
            (AccountStatus.DEACTIVATED, AccountStatus.ACTIVE),
            (AccountStatus.PENDING_VERIFICATION, AccountStatus.ACTIVE),
            (AccountStatus.DEACTIVATED_PENDING_VERIFICATION, AccountStatus.ACTIVE),
        ],
    )
    def test_next_status_after_activation(self, status, expected):
        assert (
            AccountStatusPolicy.next_status_after_activation(status=status) is expected
        )

    @pytest.mark.parametrize(
        ("status", "is_verified", "expected"),
        [
            # Restricted-before-verification accounts return to pending.
            (
                AccountStatus.SUSPENDED_PENDING_VERIFICATION,
                False,
                AccountStatus.PENDING_VERIFICATION,
            ),
            (
                AccountStatus.LOCKED_PENDING_VERIFICATION,
                False,
                AccountStatus.PENDING_VERIFICATION,
            ),
            # A verified suspended/locked/deactivated account restores to ACTIVE.
            (AccountStatus.SUSPENDED, True, AccountStatus.ACTIVE),
            (AccountStatus.LOCKED, True, AccountStatus.ACTIVE),
            (AccountStatus.DEACTIVATED, True, AccountStatus.ACTIVE),
        ],
    )
    def test_next_status_after_restore(self, status, is_verified, expected):
        assert (
            AccountStatusPolicy.next_status_after_restore(
                status=status,
                is_verified=is_verified,
            )
            is expected
        )

    def test_next_status_after_restore_rejects_unverified_non_pending(self):
        with pytest.raises(AccountCannotBeActivated):
            AccountStatusPolicy.next_status_after_restore(
                status=AccountStatus.SUSPENDED,
                is_verified=False,
            )

    @pytest.mark.parametrize(
        ("status", "is_verified", "expected"),
        [
            (
                AccountStatus.SUSPENDED_PENDING_VERIFICATION,
                False,
                AccountStatus.PENDING_VERIFICATION,
            ),
            (
                AccountStatus.LOCKED_PENDING_VERIFICATION,
                False,
                AccountStatus.PENDING_VERIFICATION,
            ),
            (AccountStatus.SUSPENDED, True, AccountStatus.ACTIVE),
            (AccountStatus.LOCKED, True, AccountStatus.ACTIVE),
            (AccountStatus.DEACTIVATED, True, AccountStatus.ACTIVE),
        ],
    )
    def test_next_status_after_unlock(self, status, is_verified, expected):
        assert (
            AccountStatusPolicy.next_status_after_unlock(
                status=status,
                is_verified=is_verified,
            )
            is expected
        )

    def test_next_status_after_unlock_rejects_unverified_non_pending(self):
        with pytest.raises(AccountCannotBeActivated):
            AccountStatusPolicy.next_status_after_unlock(
                status=AccountStatus.LOCKED,
                is_verified=False,
            )

    @pytest.mark.parametrize(
        ("status", "expected"),
        [
            # Verified sources drop the verified dimension (the new address
            # must be re-verified).
            (AccountStatus.ACTIVE, AccountStatus.PENDING_VERIFICATION),
            (
                AccountStatus.DEACTIVATED,
                AccountStatus.DEACTIVATED_PENDING_VERIFICATION,
            ),
            (
                AccountStatus.SUSPENDED,
                AccountStatus.SUSPENDED_PENDING_VERIFICATION,
            ),
            (
                AccountStatus.LOCKED,
                AccountStatus.LOCKED_PENDING_VERIFICATION,
            ),
            # Already-unverified sources keep their state: only the identifier
            # changed, there is no further unverified state to drop into.
            (
                AccountStatus.PENDING_VERIFICATION,
                AccountStatus.PENDING_VERIFICATION,
            ),
            (
                AccountStatus.DEACTIVATED_PENDING_VERIFICATION,
                AccountStatus.DEACTIVATED_PENDING_VERIFICATION,
            ),
            (
                AccountStatus.SUSPENDED_PENDING_VERIFICATION,
                AccountStatus.SUSPENDED_PENDING_VERIFICATION,
            ),
            (
                AccountStatus.LOCKED_PENDING_VERIFICATION,
                AccountStatus.LOCKED_PENDING_VERIFICATION,
            ),
        ],
    )
    def test_next_status_after_email_change(self, status, expected):
        assert (
            AccountStatusPolicy.next_status_after_email_change(status=status)
            is expected
        )
        assert (
            AccountStatusPolicy.transition(
                status=status,
                action=AccountAction.CHANGE_EMAIL,
            )
            is expected
        )


class TestIllegalTransitions:
    """Spot-checks that cross-action pairs are rejected by the table."""

    @pytest.mark.parametrize(
        ("status", "action"),
        [
            (AccountStatus.ACTIVE, AccountAction.VERIFY),
            (AccountStatus.DEACTIVATED, AccountAction.VERIFY),
            (AccountStatus.SUSPENDED, AccountAction.VERIFY),
            (AccountStatus.LOCKED, AccountAction.VERIFY),
            (AccountStatus.DEACTIVATED, AccountAction.DEACTIVATE),
            (AccountStatus.DEACTIVATED_PENDING_VERIFICATION, AccountAction.DEACTIVATE),
            (AccountStatus.SUSPENDED, AccountAction.SUSPEND),
            (AccountStatus.SUSPENDED_PENDING_VERIFICATION, AccountAction.SUSPEND),
            (AccountStatus.LOCKED, AccountAction.LOCK),
            (AccountStatus.LOCKED_PENDING_VERIFICATION, AccountAction.LOCK),
            (AccountStatus.ACTIVE, AccountAction.RESTORE),
            (AccountStatus.PENDING_VERIFICATION, AccountAction.RESTORE),
            (AccountStatus.ACTIVE, AccountAction.UNLOCK),
            (AccountStatus.PENDING_VERIFICATION, AccountAction.UNLOCK),
            (AccountStatus.SUSPENDED, AccountAction.ACTIVATE),
            (AccountStatus.SUSPENDED_PENDING_VERIFICATION, AccountAction.ACTIVATE),
            (AccountStatus.LOCKED, AccountAction.ACTIVATE),
            (AccountStatus.LOCKED_PENDING_VERIFICATION, AccountAction.ACTIVATE),
        ],
    )
    def test_undefined_pairs_are_rejected(self, status, action):
        with pytest.raises(AccountTransitionNotAllowed):
            AccountStatusPolicy.transition(status=status, action=action)
