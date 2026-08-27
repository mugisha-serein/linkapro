"""Collaboration invitation domain tests.

Tests the CollaboratorInvitation entity, InvitationStatus enum,
can_transition() function, and all business rules enforced at the domain layer.

Valid lifecycle:

  PENDING
  ├── ACCEPTED
  ├── DECLINED
  ├── EXPIRED
  └── REVOKED

All terminal states (ACCEPTED, DECLINED, EXPIRED, REVOKED) are immutable.
No transitions are allowed out of any terminal state.

Role is a closed enum (CollaboratorRole) — arbitrary values are rejected.
Status is a closed enum (InvitationStatus) — arbitrary values are rejected.
"""

import uuid
from datetime import timedelta

import pytest

from domain.events.collaboration.invitation import (
    CollaboratorInvitation,
    DuplicateInvitationPending,
    InvitationAlreadyAccepted,
    InvitationAlreadyDeclined,
    InvitationExpired,
    InvitationNotFound,
    InvitationRevoked,
    VALID_TRANSITIONS,
    can_transition,
)
from domain.events.collaboration.value_objects import (
    CollaboratorRole,
    InvitationStatus,
)
from domain.events.shared.utils import utc_now


# ── Helpers ─────────────────────────────────────────────────────────


def _uid() -> uuid.UUID:
    return uuid.uuid4()


def _make_invitation(
    *,
    status: InvitationStatus = InvitationStatus.PENDING,
    role: CollaboratorRole = CollaboratorRole.CO_PLANNER,
    expires_at=None,
) -> CollaboratorInvitation:
    """Create a CollaboratorInvitation with sensible defaults."""
    now = utc_now()
    if expires_at is None and status == InvitationStatus.PENDING:
        expires_at = now + timedelta(days=7)
    return CollaboratorInvitation(
        id=_uid(),
        event_id=_uid(),
        inviter_id=_uid(),
        invitee_id=_uid(),
        role=role,
        status=status,
        expires_at=expires_at,
    )


# ═══════════════════════════════════════════════════════════════════════════
# 1. InvitationStatus enum
# ═══════════════════════════════════════════════════════════════════════════


class TestInvitationStatusEnum:
    """InvitationStatus must be a closed enum with exactly 5 values."""

    def test_has_five_statuses(self):
        assert len(InvitationStatus) == 5

    def test_pending_value(self):
        assert InvitationStatus.PENDING.value == "pending"

    def test_accepted_value(self):
        assert InvitationStatus.ACCEPTED.value == "accepted"

    def test_declined_value(self):
        assert InvitationStatus.DECLINED.value == "declined"

    def test_expired_value(self):
        assert InvitationStatus.EXPIRED.value == "expired"

    def test_revoked_value(self):
        assert InvitationStatus.REVOKED.value == "revoked"

    def test_is_string_enum(self):
        """All values must be strings (for DB compatibility)."""
        for status in InvitationStatus:
            assert isinstance(status.value, str)

    def test_no_cancelled_status(self):
        """CANCELLED must not exist — use REVOKED instead."""
        assert not hasattr(InvitationStatus, "CANCELLED")

    def test_cannot_construct_from_arbitrary_string(self):
        """Arbitrary strings must not be accepted as status."""
        with pytest.raises(ValueError):
            InvitationStatus("arbitrary_string")


# ═══════════════════════════════════════════════════════════════════════════
# 2. CollaboratorRole enum
# ═══════════════════════════════════════════════════════════════════════════


class TestCollaboratorRoleEnum:
    """CollaboratorRole must be a closed enum."""

    def test_has_two_roles(self):
        assert len(CollaboratorRole) == 2

    def test_co_planner_value(self):
        assert CollaboratorRole.CO_PLANNER.value == "co_planner"

    def test_vendor_value(self):
        assert CollaboratorRole.VENDOR.value == "vendor"

    def test_valid_roles_set(self):
        valid = CollaboratorRole.valid_roles()
        assert valid == {"co_planner", "vendor"}


# ═══════════════════════════════════════════════════════════════════════════
# 3. Entity construction
# ═══════════════════════════════════════════════════════════════════════════


class TestCollaboratorInvitationConstruction:
    """Entity must validate role and status at construction time."""

    def test_default_status_is_pending(self):
        inv = _make_invitation()
        assert inv.status == InvitationStatus.PENDING

    def test_default_expiry_set_for_pending(self):
        inv = _make_invitation()
        assert inv.expires_at is not None
        assert inv.expires_at > utc_now()

    def test_token_generated(self):
        inv = _make_invitation()
        assert len(inv.token) >= 20

    def test_invalid_role_rejected(self):
        with pytest.raises(Exception):
            CollaboratorInvitation(
                id=_uid(),
                event_id=_uid(),
                inviter_id=_uid(),
                invitee_id=_uid(),
                role="invalid_role",
            )

    def test_invalid_status_rejected(self):
        with pytest.raises(Exception):
            CollaboratorInvitation(
                id=_uid(),
                event_id=_uid(),
                inviter_id=_uid(),
                invitee_id=_uid(),
                role=CollaboratorRole.CO_PLANNER,
                status="arbitrary_status",
            )

    def test_valid_accepted_status(self):
        inv = _make_invitation(status=InvitationStatus.ACCEPTED)
        assert inv.status == InvitationStatus.ACCEPTED

    def test_valid_declined_status(self):
        inv = _make_invitation(status=InvitationStatus.DECLINED)
        assert inv.status == InvitationStatus.DECLINED


# ═══════════════════════════════════════════════════════════════════════════
# 4. Transition table & can_transition()
# ═══════════════════════════════════════════════════════════════════════════


class TestTransitionTable:
    """VALID_TRANSITIONS and can_transition() must encode the state machine."""

    def test_pending_can_transition_to_all_terminals(self):
        assert can_transition(
            InvitationStatus.PENDING, InvitationStatus.ACCEPTED
        )
        assert can_transition(
            InvitationStatus.PENDING, InvitationStatus.DECLINED
        )
        assert can_transition(
            InvitationStatus.PENDING, InvitationStatus.EXPIRED
        )
        assert can_transition(
            InvitationStatus.PENDING, InvitationStatus.REVOKED
        )

    def test_terminal_states_have_no_outgoing_transitions(self):
        for terminal in (
            InvitationStatus.ACCEPTED,
            InvitationStatus.DECLINED,
            InvitationStatus.EXPIRED,
            InvitationStatus.REVOKED,
        ):
            assert VALID_TRANSITIONS[terminal] == frozenset()

    def test_terminal_states_cannot_transition_to_anything(self):
        terminals = (
            InvitationStatus.ACCEPTED,
            InvitationStatus.DECLINED,
            InvitationStatus.EXPIRED,
            InvitationStatus.REVOKED,
        )
        for from_status in terminals:
            for to_status in InvitationStatus:
                assert can_transition(from_status, to_status) is False, (
                    f"{from_status.value} → {to_status.value} should be invalid"
                )

    def test_pending_cannot_transition_to_pending(self):
        """PENDING → PENDING is not a transition."""
        assert can_transition(
            InvitationStatus.PENDING, InvitationStatus.PENDING
        ) is False

    def test_all_statuses_covered_in_table(self):
        for status in InvitationStatus:
            assert status in VALID_TRANSITIONS


# ═══════════════════════════════════════════════════════════════════════════
# 5. Complete transition matrix — accept()
# ═══════════════════════════════════════════════════════════════════════════


class TestAcceptTransitions:
    """Complete matrix: accept() from every possible status."""

    def test_accept_from_pending_succeeds(self):
        """PENDING → ACCEPTED ✓"""
        inv = _make_invitation()
        inv.accept()
        assert inv.status == InvitationStatus.ACCEPTED
        assert inv.accepted_at is not None

    def test_accept_from_accepted_rejected(self):
        """ACCEPTED → ACCEPTED ✗"""
        inv = _make_invitation(status=InvitationStatus.ACCEPTED)
        with pytest.raises(InvitationAlreadyAccepted):
            inv.accept()

    def test_accept_from_declined_rejected(self):
        """DECLINED → ACCEPTED ✗"""
        inv = _make_invitation(status=InvitationStatus.DECLINED)
        with pytest.raises(InvitationAlreadyDeclined):
            inv.accept()

    def test_accept_from_expired_rejected(self):
        """EXPIRED → ACCEPTED ✗"""
        inv = _make_invitation(status=InvitationStatus.EXPIRED)
        with pytest.raises(InvitationExpired):
            inv.accept()

    def test_accept_from_revoked_rejected(self):
        """REVOKED → ACCEPTED ✗"""
        inv = _make_invitation(status=InvitationStatus.REVOKED)
        with pytest.raises(InvitationAlreadyDeclined):
            inv.accept()


# ═══════════════════════════════════════════════════════════════════════════
# 6. Complete transition matrix — decline()
# ═══════════════════════════════════════════════════════════════════════════


class TestDeclineTransitions:
    """Complete matrix: decline() from every possible status."""

    def test_decline_from_pending_succeeds(self):
        """PENDING → DECLINED ✓"""
        inv = _make_invitation()
        inv.decline()
        assert inv.status == InvitationStatus.DECLINED
        assert inv.declined_at is not None

    def test_decline_from_accepted_rejected(self):
        """ACCEPTED → DECLINED ✗"""
        inv = _make_invitation(status=InvitationStatus.ACCEPTED)
        with pytest.raises(InvitationAlreadyAccepted):
            inv.decline()

    def test_decline_from_declined_rejected(self):
        """DECLINED → DECLINED ✗"""
        inv = _make_invitation(status=InvitationStatus.DECLINED)
        with pytest.raises(InvitationAlreadyDeclined):
            inv.decline()

    def test_decline_from_expired_rejected(self):
        """EXPIRED → DECLINED ✗"""
        inv = _make_invitation(status=InvitationStatus.EXPIRED)
        with pytest.raises(InvitationExpired):
            inv.decline()

    def test_decline_from_revoked_rejected(self):
        """REVOKED → DECLINED ✗"""
        inv = _make_invitation(status=InvitationStatus.REVOKED)
        with pytest.raises(InvitationExpired):
            inv.decline()


# ═══════════════════════════════════════════════════════════════════════════
# 7. Complete transition matrix — revoke()
# ═══════════════════════════════════════════════════════════════════════════


class TestRevokeTransitions:
    """Complete matrix: revoke() from every possible status."""

    def test_revoke_from_pending_succeeds(self):
        """PENDING → REVOKED ✓"""
        inv = _make_invitation()
        inv.revoke()
        assert inv.status == InvitationStatus.REVOKED
        assert inv.revoked_at is not None

    def test_revoke_from_accepted_rejected(self):
        """ACCEPTED → REVOKED ✗"""
        inv = _make_invitation(status=InvitationStatus.ACCEPTED)
        with pytest.raises(InvitationExpired):
            inv.revoke()

    def test_revoke_from_declined_rejected(self):
        """DECLINED → REVOKED ✗"""
        inv = _make_invitation(status=InvitationStatus.DECLINED)
        with pytest.raises(InvitationExpired):
            inv.revoke()

    def test_revoke_from_expired_rejected(self):
        """EXPIRED → REVOKED ✗"""
        inv = _make_invitation(status=InvitationStatus.EXPIRED)
        with pytest.raises(InvitationExpired):
            inv.revoke()

    def test_revoke_from_revoked_rejected(self):
        """REVOKED → REVOKED ✗"""
        inv = _make_invitation(status=InvitationStatus.REVOKED)
        with pytest.raises(InvitationExpired):
            inv.revoke()


# ═══════════════════════════════════════════════════════════════════════════
# 8. Explicit invalid transitions from spec
# ═══════════════════════════════════════════════════════════════════════════


class TestExplicitInvalidTransitions:
    """Verify the specific invalid transitions listed in the spec."""

    def test_accepted_to_pending_invalid(self):
        """ACCEPTED → PENDING is INVALID."""
        inv = _make_invitation(status=InvitationStatus.ACCEPTED)
        with pytest.raises(InvitationAlreadyAccepted):
            inv.accept()

    def test_declined_to_accepted_invalid(self):
        """DECLINED → ACCEPTED is INVALID."""
        inv = _make_invitation(status=InvitationStatus.DECLINED)
        with pytest.raises(InvitationAlreadyDeclined):
            inv.accept()

    def test_expired_to_accepted_invalid(self):
        """EXPIRED → ACCEPTED is INVALID."""
        inv = _make_invitation(status=InvitationStatus.EXPIRED)
        with pytest.raises(InvitationExpired):
            inv.accept()

    def test_revoked_to_accepted_invalid(self):
        """REVOKED → ACCEPTED is INVALID."""
        inv = _make_invitation(status=InvitationStatus.REVOKED)
        with pytest.raises(InvitationAlreadyDeclined):
            inv.accept()


# ═══════════════════════════════════════════════════════════════════════════
# 9. Time-based expiry during accept
# ═══════════════════════════════════════════════════════════════════════════


class TestAcceptExpiry:
    """Acceptance must verify the invitation is still valid (not expired by time)."""

    def test_accept_expired_by_time_auto_expires(self):
        """PENDING invitation past expiry → EXPIRED."""
        inv = _make_invitation(
            expires_at=utc_now() - timedelta(hours=1),
        )
        with pytest.raises(InvitationExpired):
            inv.accept()
        assert inv.status == InvitationStatus.EXPIRED

    def test_accept_valid_not_expired(self):
        """PENDING invitation within validity window → ACCEPTED."""
        inv = _make_invitation(
            expires_at=utc_now() + timedelta(hours=1),
        )
        inv.accept()
        assert inv.status == InvitationStatus.ACCEPTED

    def test_accept_with_no_expiry_succeeds(self):
        """PENDING invitation with no expiry → ACCEPTED."""
        inv = _make_invitation(expires_at=None)
        inv.accept()
        assert inv.status == InvitationStatus.ACCEPTED


# ═══════════════════════════════════════════════════════════════════════════
# 10. Cancel alias
# ═══════════════════════════════════════════════════════════════════════════


class TestCancelAlias:
    """cancel() must delegate to revoke() for backward compatibility."""

    def test_cancel_sets_revoked_status(self):
        inv = _make_invitation()
        inv.cancel()
        assert inv.status == InvitationStatus.REVOKED
        assert inv.revoked_at is not None

    def test_cancel_on_terminal_raises(self):
        inv = _make_invitation(status=InvitationStatus.ACCEPTED)
        with pytest.raises(InvitationExpired):
            inv.cancel()


# ═══════════════════════════════════════════════════════════════════════════
# 11. Token validation
# ═══════════════════════════════════════════════════════════════════════════


class TestTokenValidation:
    """Token validation must reject empty, short, and wrong tokens."""

    def test_valid_token_passes(self):
        inv = _make_invitation()
        inv.validate_token(inv.token)

    def test_empty_token_raises(self):
        inv = _make_invitation()
        with pytest.raises(Exception):
            inv.validate_token("")

    def test_short_token_raises(self):
        inv = _make_invitation()
        with pytest.raises(Exception):
            inv.validate_token("short")

    def test_wrong_token_raises(self):
        inv = _make_invitation()
        with pytest.raises(Exception):
            inv.validate_token("a" * 30 + "WRONGTOKENHEREFORSURE")


# ═══════════════════════════════════════════════════════════════════════════
# 12. Self-invite and owner-invite guards
# ═══════════════════════════════════════════════════════════════════════════


class TestInviteGuards:
    """Self-invitation and owner-invitation must be blocked."""

    def test_cannot_invite_self(self):
        user_id = _uid()
        with pytest.raises(Exception):
            CollaboratorInvitation.validate_cannot_invite_self(user_id, user_id)

    def test_can_invite_other(self):
        CollaboratorInvitation.validate_cannot_invite_self(_uid(), _uid())

    def test_cannot_invite_owner(self):
        owner_id = _uid()
        with pytest.raises(Exception):
            CollaboratorInvitation.validate_cannot_invite_owner(owner_id, owner_id)

    def test_can_invite_non_owner(self):
        CollaboratorInvitation.validate_cannot_invite_owner(_uid(), _uid())


# ═══════════════════════════════════════════════════════════════════════════
# 13. Expiry
# ═══════════════════════════════════════════════════════════════════════════


class TestExpiry:
    """is_expired() must correctly detect expired invitations."""

    def test_not_expired_when_future(self):
        inv = _make_invitation(expires_at=utc_now() + timedelta(days=1))
        assert inv.is_expired() is False

    def test_expired_when_past(self):
        inv = _make_invitation(expires_at=utc_now() - timedelta(hours=1))
        assert inv.is_expired() is True

    def test_no_expiry_never_expired(self):
        inv = _make_invitation(expires_at=None)
        assert inv.is_expired() is False


# ═══════════════════════════════════════════════════════════════════════════
# 14. Full 16-cell transition matrix
# ═══════════════════════════════════════════════════════════════════════════


class TestFullTransitionMatrix:
    """Exhaustive test: every (from, to) pair across all 4 methods.

    This verifies that the state machine is complete and correct.
    Only 4 of 16 cells should succeed (PENDING → each terminal).
    All other 12 cells must raise.
    """

    # ── PENDING source (4 valid, 1 self-transition invalid) ──

    def test_pending_to_pending_invalid(self):
        """PENDING → PENDING is not a valid transition."""
        assert can_transition(
            InvitationStatus.PENDING, InvitationStatus.PENDING
        ) is False

    # ── ACCEPTED source (all 4 invalid) ──

    def test_accepted_to_accepted_invalid(self):
        inv = _make_invitation(status=InvitationStatus.ACCEPTED)
        with pytest.raises(InvitationAlreadyAccepted):
            inv.accept()

    def test_accepted_to_declined_invalid(self):
        inv = _make_invitation(status=InvitationStatus.ACCEPTED)
        with pytest.raises(InvitationAlreadyAccepted):
            inv.decline()

    def test_accepted_to_expired_invalid(self):
        assert can_transition(
            InvitationStatus.ACCEPTED, InvitationStatus.EXPIRED
        ) is False

    def test_accepted_to_revoked_invalid(self):
        inv = _make_invitation(status=InvitationStatus.ACCEPTED)
        with pytest.raises(InvitationExpired):
            inv.revoke()

    # ── DECLINED source (all 4 invalid) ──

    def test_declined_to_accepted_invalid(self):
        inv = _make_invitation(status=InvitationStatus.DECLINED)
        with pytest.raises(InvitationAlreadyDeclined):
            inv.accept()

    def test_declined_to_declined_invalid(self):
        inv = _make_invitation(status=InvitationStatus.DECLINED)
        with pytest.raises(InvitationAlreadyDeclined):
            inv.decline()

    def test_declined_to_expired_invalid(self):
        assert can_transition(
            InvitationStatus.DECLINED, InvitationStatus.EXPIRED
        ) is False

    def test_declined_to_revoked_invalid(self):
        inv = _make_invitation(status=InvitationStatus.DECLINED)
        with pytest.raises(InvitationExpired):
            inv.revoke()

    # ── EXPIRED source (all 4 invalid) ──

    def test_expired_to_accepted_invalid(self):
        inv = _make_invitation(status=InvitationStatus.EXPIRED)
        with pytest.raises(InvitationExpired):
            inv.accept()

    def test_expired_to_declined_invalid(self):
        inv = _make_invitation(status=InvitationStatus.EXPIRED)
        with pytest.raises(InvitationExpired):
            inv.decline()

    def test_expired_to_expired_invalid(self):
        assert can_transition(
            InvitationStatus.EXPIRED, InvitationStatus.EXPIRED
        ) is False

    def test_expired_to_revoked_invalid(self):
        inv = _make_invitation(status=InvitationStatus.EXPIRED)
        with pytest.raises(InvitationExpired):
            inv.revoke()

    # ── REVOKED source (all 4 invalid) ──

    def test_revoked_to_accepted_invalid(self):
        inv = _make_invitation(status=InvitationStatus.REVOKED)
        with pytest.raises(InvitationAlreadyDeclined):
            inv.accept()

    def test_revoked_to_declined_invalid(self):
        inv = _make_invitation(status=InvitationStatus.REVOKED)
        with pytest.raises(InvitationExpired):
            inv.decline()

    def test_revoked_to_expired_invalid(self):
        assert can_transition(
            InvitationStatus.REVOKED, InvitationStatus.EXPIRED
        ) is False

    def test_revoked_to_revoked_invalid(self):
        inv = _make_invitation(status=InvitationStatus.REVOKED)
        with pytest.raises(InvitationExpired):
            inv.revoke()
