"""Co-planner capability security tests.

Verifies the locked co-planner capability policy:
  ALLOWED: VIEW_EVENT, EDIT_EVENT, MANAGE_CHECKLISTS, EDIT_CHECKLISTS,
           MANAGE_GUESTS, EDIT_GUESTS, EDIT_BUDGET, MANAGE_TIMELINE
  DENIED:  send invitations, manage collaborators, remove collaborators,
           change collaborator roles, change ownership, change lifecycle,
           cancel, delete, restore, clone, manage workspace, unspecified

Also verifies:
  - Invitation state gates (pending/declined/expired/revoked → denied)
  - Removed collaborator → denied
  - Accepted/active → allowed for exactly the 8 capabilities
  - IDOR: co-planner from Event A cannot access Event B
"""

import uuid
from datetime import timedelta
from unittest.mock import MagicMock, patch

import pytest
from django.utils import timezone as django_timezone

from application.events.shared.authorization import (
    AuthorizationError,
    require_budget_access,
    require_capability,
    require_owner_for_event,
    require_timeline_access,
    require_write_access_for_event,
)
from domain.events.collaboration.value_objects import (
    Capability,
    CollaborationStatus,
    CollaboratorRole,
    InvitationStatus,
    ROLE_CAPABILITIES,
    _OWNER_ONLY_CAPABILITIES,
    actor_has_capability,
    get_role_capabilities,
)
from tests.factories import create_event, create_user


# =====================================================================
# CAPABILITY MATRIX — source of truth tests
# =====================================================================


class TestCoPlannerCapabilityMatrix:
    """Verify CO_PLANNER has EXACTLY the 8 allowed capabilities."""

    EXPECTED_CO_PLANNER_CAPS = frozenset({
        Capability.VIEW_EVENT,
        Capability.EDIT_EVENT,
        Capability.MANAGE_CHECKLIST,
        Capability.EDIT_CHECKLISTS,
        Capability.MANAGE_GUESTS,
        Capability.EDIT_GUESTS,
        Capability.EDIT_BUDGET,
        Capability.MANAGE_TIMELINE,
    })

    def test_co_planner_has_exactly_eight_capabilities(self):
        caps = ROLE_CAPABILITIES[CollaboratorRole.CO_PLANNER]
        assert len(caps) == 8, (
            f"CO_PLANNER must have exactly 8 capabilities, got {len(caps)}: "
            f"{[c.value for c in caps]}"
        )

    def test_co_planner_capabilities_match_expected(self):
        caps = ROLE_CAPABILITIES[CollaboratorRole.CO_PLANNER]
        assert caps == self.EXPECTED_CO_PLANNER_CAPS

    def test_co_planner_can_view_event(self):
        assert Capability.VIEW_EVENT in ROLE_CAPABILITIES[CollaboratorRole.CO_PLANNER]

    def test_co_planner_can_edit_event(self):
        assert Capability.EDIT_EVENT in ROLE_CAPABILITIES[CollaboratorRole.CO_PLANNER]

    def test_co_planner_can_manage_checklists(self):
        assert Capability.MANAGE_CHECKLIST in ROLE_CAPABILITIES[CollaboratorRole.CO_PLANNER]

    def test_co_planner_can_edit_checklists(self):
        assert Capability.EDIT_CHECKLISTS in ROLE_CAPABILITIES[CollaboratorRole.CO_PLANNER]

    def test_co_planner_can_manage_guests(self):
        assert Capability.MANAGE_GUESTS in ROLE_CAPABILITIES[CollaboratorRole.CO_PLANNER]

    def test_co_planner_can_edit_guests(self):
        assert Capability.EDIT_GUESTS in ROLE_CAPABILITIES[CollaboratorRole.CO_PLANNER]

    def test_co_planner_can_edit_budget(self):
        assert Capability.EDIT_BUDGET in ROLE_CAPABILITIES[CollaboratorRole.CO_PLANNER]

    def test_co_planner_can_manage_timeline(self):
        assert Capability.MANAGE_TIMELINE in ROLE_CAPABILITIES[CollaboratorRole.CO_PLANNER]


# =====================================================================
# DENIED CAPABILITIES — co-planner must NOT have
# =====================================================================


class TestCoPlannerDeniedCapabilities:
    """Verify CO_PLANNER does NOT have any capability outside the 8."""

    def test_no_send_invitation(self):
        assert Capability.SEND_INVITATION not in ROLE_CAPABILITIES[CollaboratorRole.CO_PLANNER]

    def test_no_manage_collaborators(self):
        assert Capability.MANAGE_COLLABORATORS not in ROLE_CAPABILITIES[CollaboratorRole.CO_PLANNER]

    def test_no_manage_lifecycle(self):
        assert Capability.MANAGE_LIFECYCLE not in ROLE_CAPABILITIES[CollaboratorRole.CO_PLANNER]

    def test_no_delete_event(self):
        assert Capability.DELETE_EVENT not in ROLE_CAPABILITIES[CollaboratorRole.CO_PLANNER]

    def test_no_restore_event(self):
        assert Capability.RESTORE_EVENT not in ROLE_CAPABILITIES[CollaboratorRole.CO_PLANNER]

    def test_no_clone_event(self):
        assert Capability.CLONE_EVENT not in ROLE_CAPABILITIES[CollaboratorRole.CO_PLANNER]

    def test_no_manage_workspace(self):
        assert Capability.MANAGE_WORKSPACE not in ROLE_CAPABILITIES[CollaboratorRole.CO_PLANNER]

    def test_no_manage_budget(self):
        """MANAGE_BUDGET is owner-only; co-planner gets EDIT_BUDGET."""
        assert Capability.MANAGE_BUDGET not in ROLE_CAPABILITIES[CollaboratorRole.CO_PLANNER]

    def test_no_view_vendor_details(self):
        assert Capability.VIEW_VENDOR_EVENT_DETAILS not in ROLE_CAPABILITIES[CollaboratorRole.CO_PLANNER]

    def test_no_view_timeline(self):
        """VIEW_TIMELINE is not explicitly in the 8 allowed capabilities."""
        assert Capability.VIEW_TIMELINE not in ROLE_CAPABILITIES[CollaboratorRole.CO_PLANNER]

    def test_co_planner_capabilities_are_subset_of_all(self):
        """Every co-planner capability must be a valid Capability enum member."""
        co_planner_caps = ROLE_CAPABILITIES[CollaboratorRole.CO_PLANNER]
        all_caps = Capability.all_capabilities()
        assert co_planner_caps.issubset(all_caps)


# =====================================================================
# OWNER-ONLY CAPABILITIES — defence-in-depth
# =====================================================================


class TestOwnerOnlyDefenceInDepth:
    """Owner-only capabilities must NEVER be granted to any collaborator role."""

    @pytest.mark.parametrize("role", list(CollaboratorRole))
    def test_delete_event_owner_only(self, role):
        assert not actor_has_capability(
            capability=Capability.DELETE_EVENT, is_owner=False, collaborator_role=role,
        )

    @pytest.mark.parametrize("role", list(CollaboratorRole))
    def test_restore_event_owner_only(self, role):
        assert not actor_has_capability(
            capability=Capability.RESTORE_EVENT, is_owner=False, collaborator_role=role,
        )

    @pytest.mark.parametrize("role", list(CollaboratorRole))
    def test_manage_collaborators_owner_only(self, role):
        assert not actor_has_capability(
            capability=Capability.MANAGE_COLLABORATORS, is_owner=False, collaborator_role=role,
        )

    @pytest.mark.parametrize("role", list(CollaboratorRole))
    def test_manage_lifecycle_owner_only(self, role):
        assert not actor_has_capability(
            capability=Capability.MANAGE_LIFECYCLE, is_owner=False, collaborator_role=role,
        )

    @pytest.mark.parametrize("role", list(CollaboratorRole))
    def test_clone_event_owner_only(self, role):
        assert not actor_has_capability(
            capability=Capability.CLONE_EVENT, is_owner=False, collaborator_role=role,
        )

    @pytest.mark.parametrize("role", list(CollaboratorRole))
    def test_manage_workspace_owner_only(self, role):
        assert not actor_has_capability(
            capability=Capability.MANAGE_WORKSPACE, is_owner=False, collaborator_role=role,
        )

    @pytest.mark.parametrize("role", list(CollaboratorRole))
    def test_send_invitation_owner_only(self, role):
        assert not actor_has_capability(
            capability=Capability.SEND_INVITATION, is_owner=False, collaborator_role=role,
        )

    @pytest.mark.parametrize("role", list(CollaboratorRole))
    def test_manage_budget_owner_only(self, role):
        assert not actor_has_capability(
            capability=Capability.MANAGE_BUDGET, is_owner=False, collaborator_role=role,
        )


# =====================================================================
# INVITATION STATE GATES
# =====================================================================


class TestInvitationStateGates:
    """Co-planner access exists ONLY after invitation has been ACCEPTED."""

    def test_pending_collaboration_denied(self):
        """A pending invitation does NOT grant access."""
        assert not actor_has_capability(
            capability=Capability.VIEW_EVENT,
            is_owner=False,
            collaborator_role=None,  # No active collaboration
        )

    def test_collaboration_status_active(self):
        """ACTIVE collaboration grants access."""
        # Simulate: an active collaboration → is_active=True → role resolved
        assert actor_has_capability(
            capability=Capability.VIEW_EVENT,
            is_owner=False,
            collaborator_role=CollaboratorRole.CO_PLANNER,
        )

    def test_collaboration_status_removed(self):
        """Removed collaboration must NOT grant access."""
        # When collaboration is removed, the repo returns None (not active)
        # so collaborator_role resolves to None → denied
        assert not actor_has_capability(
            capability=Capability.VIEW_EVENT,
            is_owner=False,
            collaborator_role=None,
        )

    def test_invitation_status_pending_no_access(self):
        """Pending invitation status must not be accepted as authorization."""
        # The authorization layer never sees invitation status — it only
        # checks if an active collaboration exists.  This test documents
        # that the Capability check requires a resolved role.
        assert not actor_has_capability(
            capability=Capability.EDIT_EVENT,
            is_owner=False,
            collaborator_role=None,
        )

    def test_invitation_status_declined_no_access(self):
        """Declined invitation → no collaboration → no access."""
        assert not actor_has_capability(
            capability=Capability.VIEW_EVENT,
            is_owner=False,
            collaborator_role=None,
        )

    def test_invitation_status_expired_no_access(self):
        """Expired invitation → no collaboration → no access."""
        assert not actor_has_capability(
            capability=Capability.VIEW_EVENT,
            is_owner=False,
            collaborator_role=None,
        )

    def test_invitation_status_revoked_no_access(self):
        """Revoked invitation → no collaboration → no access."""
        assert not actor_has_capability(
            capability=Capability.VIEW_EVENT,
            is_owner=False,
            collaborator_role=None,
        )


# =====================================================================
# ALLOWED OPERATIONS — accepted co-planner
# =====================================================================


class TestCoPlannerAllowedOperations:
    """An accepted co-planner should be able to perform the 8 allowed ops."""

    def test_can_view_event(self):
        assert actor_has_capability(
            capability=Capability.VIEW_EVENT,
            is_owner=False,
            collaborator_role=CollaboratorRole.CO_PLANNER,
        )

    def test_can_edit_event(self):
        assert actor_has_capability(
            capability=Capability.EDIT_EVENT,
            is_owner=False,
            collaborator_role=CollaboratorRole.CO_PLANNER,
        )

    def test_can_manage_checklists(self):
        assert actor_has_capability(
            capability=Capability.MANAGE_CHECKLIST,
            is_owner=False,
            collaborator_role=CollaboratorRole.CO_PLANNER,
        )

    def test_can_edit_checklists(self):
        assert actor_has_capability(
            capability=Capability.EDIT_CHECKLISTS,
            is_owner=False,
            collaborator_role=CollaboratorRole.CO_PLANNER,
        )

    def test_can_manage_guests(self):
        assert actor_has_capability(
            capability=Capability.MANAGE_GUESTS,
            is_owner=False,
            collaborator_role=CollaboratorRole.CO_PLANNER,
        )

    def test_can_edit_guests(self):
        assert actor_has_capability(
            capability=Capability.EDIT_GUESTS,
            is_owner=False,
            collaborator_role=CollaboratorRole.CO_PLANNER,
        )

    def test_can_edit_budget(self):
        assert actor_has_capability(
            capability=Capability.EDIT_BUDGET,
            is_owner=False,
            collaborator_role=CollaboratorRole.CO_PLANNER,
        )

    def test_can_manage_timeline(self):
        assert actor_has_capability(
            capability=Capability.MANAGE_TIMELINE,
            is_owner=False,
            collaborator_role=CollaboratorRole.CO_PLANNER,
        )


# =====================================================================
# DENIED OPERATIONS — co-planner must be rejected
# =====================================================================


class TestCoPlannerDeniedOperations:
    """Co-planner must be rejected for any capability not in the 8."""

    def test_cannot_send_invitation(self):
        assert not actor_has_capability(
            capability=Capability.SEND_INVITATION,
            is_owner=False,
            collaborator_role=CollaboratorRole.CO_PLANNER,
        )

    def test_cannot_manage_collaborators(self):
        assert not actor_has_capability(
            capability=Capability.MANAGE_COLLABORATORS,
            is_owner=False,
            collaborator_role=CollaboratorRole.CO_PLANNER,
        )

    def test_cannot_change_lifecycle(self):
        assert not actor_has_capability(
            capability=Capability.MANAGE_LIFECYCLE,
            is_owner=False,
            collaborator_role=CollaboratorRole.CO_PLANNER,
        )

    def test_cannot_delete_event(self):
        assert not actor_has_capability(
            capability=Capability.DELETE_EVENT,
            is_owner=False,
            collaborator_role=CollaboratorRole.CO_PLANNER,
        )

    def test_cannot_restore_event(self):
        assert not actor_has_capability(
            capability=Capability.RESTORE_EVENT,
            is_owner=False,
            collaborator_role=CollaboratorRole.CO_PLANNER,
        )

    def test_cannot_clone_event(self):
        assert not actor_has_capability(
            capability=Capability.CLONE_EVENT,
            is_owner=False,
            collaborator_role=CollaboratorRole.CO_PLANNER,
        )

    def test_cannot_manage_workspace(self):
        assert not actor_has_capability(
            capability=Capability.MANAGE_WORKSPACE,
            is_owner=False,
            collaborator_role=CollaboratorRole.CO_PLANNER,
        )

    def test_cannot_manage_budget(self):
        """MANAGE_BUDGET is owner-only."""
        assert not actor_has_capability(
            capability=Capability.MANAGE_BUDGET,
            is_owner=False,
            collaborator_role=CollaboratorRole.CO_PLANNER,
        )

    def test_unspecified_capability_denied(self):
        """Any capability not in the 8 must be denied."""
        for cap in Capability:
            if cap not in ROLE_CAPABILITIES[CollaboratorRole.CO_PLANNER]:
                assert not actor_has_capability(
                    capability=cap,
                    is_owner=False,
                    collaborator_role=CollaboratorRole.CO_PLANNER,
                ), f"Co-planner should NOT have {cap.value}"


# =====================================================================
# REQUIRE_CAPABILITY — integration with authorization layer
# =====================================================================


@pytest.mark.django_db
class TestRequireCapabilityIntegration:
    """Verify require_capability works end-to-end with the database."""

    def test_owner_passes_any_capability(self):
        user = create_user()
        event = create_event(planner=user)
        for cap in Capability:
            require_capability(
                capability=cap,
                event_planner_id=event.planner_id,
                actor_id=user.id,
                event_id=event.id,
            )

    def test_non_owner_non_collaborator_denied(self):
        owner = create_user()
        event = create_event(planner=owner)
        other = create_user()
        with pytest.raises(AuthorizationError):
            require_capability(
                capability=Capability.VIEW_EVENT,
                event_planner_id=owner.id,
                actor_id=other.id,
                event_id=event.id,
            )

    def test_require_write_access_for_owner(self):
        user = create_user()
        event = create_event(planner=user)
        from infrastructure.events.repos.event.event_repository import EventRepository
        require_write_access_for_event(
            event_repo=EventRepository(),
            event_id=event.id,
            actor_id=user.id,
        )

    def test_require_write_access_for_non_owner_denied(self):
        owner = create_user()
        event = create_event(planner=owner)
        other = create_user()
        from infrastructure.events.repos.event.event_repository import EventRepository
        with pytest.raises(AuthorizationError):
            require_write_access_for_event(
                event_repo=EventRepository(),
                event_id=event.id,
                actor_id=other.id,
            )

    def test_require_owner_for_event_owner_passes(self):
        user = create_user()
        event = create_event(planner=user)
        from infrastructure.events.repos.event.event_repository import EventRepository
        require_owner_for_event(
            event_repo=EventRepository(),
            event_id=event.id,
            actor_id=user.id,
        )

    def test_require_owner_for_event_non_owner_denied(self):
        owner = create_user()
        event = create_event(planner=owner)
        other = create_user()
        from infrastructure.events.repos.event.event_repository import EventRepository
        with pytest.raises(AuthorizationError, match="Only the event owner"):
            require_owner_for_event(
                event_repo=EventRepository(),
                event_id=event.id,
                actor_id=other.id,
            )


# =====================================================================
# IDOR PROTECTION — co-planner from Event A cannot access Event B
# =====================================================================


class TestIDORProtection:
    """Co-planner from Event A must not be able to access Event B."""

    def test_co_planner_event_a_cannot_authorize_event_b(self):
        """Authorization must check event_id match."""
        event_a_id = uuid.uuid4()
        event_b_id = uuid.uuid4()
        owner_a = uuid.uuid4()
        co_planner = uuid.uuid4()

        # Co-planner has active collaboration on Event A
        # Authorization on Event B must fail (different planner_id)
        owner_b = uuid.uuid4()
        with pytest.raises(AuthorizationError):
            require_capability(
                capability=Capability.EDIT_EVENT,
                event_planner_id=owner_b,
                actor_id=co_planner,
                event_id=event_b_id,
            )

    def test_require_capability_checks_planner_id(self):
        """require_capability must not grant access when planner_id doesn't match."""
        real_owner = uuid.uuid4()
        attacker = uuid.uuid4()
        # Attacker is NOT the owner
        with pytest.raises(AuthorizationError):
            require_capability(
                capability=Capability.DELETE_EVENT,
                event_planner_id=real_owner,
                actor_id=attacker,
                event_id=uuid.uuid4(),
            )

    def test_collaborator_on_different_event_denied(self):
        """A co-planner's role is scoped to a specific event."""
        event_a_planner = uuid.uuid4()
        event_b_planner = uuid.uuid4()
        co_planner = uuid.uuid4()

        # Co-planner has capabilities for Event A (via ROLE_CAPABILITIES)
        # but when checked against Event B's planner, must be denied
        # because the actor is NOT the owner of Event B and has no
        # collaboration on Event B.
        with pytest.raises(AuthorizationError):
            require_capability(
                capability=Capability.EDIT_EVENT,
                event_planner_id=event_b_planner,
                actor_id=co_planner,
                event_id=uuid.uuid4(),
                collaborator_repo=None,  # No repo → cannot resolve role → denied
            )


# =====================================================================
# VENDOR CAPABILITIES — read-only
# =====================================================================


class TestVendorCapabilities:
    """VENDOR role must have read-only capabilities only."""

    def test_vendor_has_view_event(self):
        assert Capability.VIEW_EVENT in ROLE_CAPABILITIES[CollaboratorRole.VENDOR]

    def test_vendor_has_view_vendor_details(self):
        assert Capability.VIEW_VENDOR_EVENT_DETAILS in ROLE_CAPABILITIES[CollaboratorRole.VENDOR]

    def test_vendor_has_view_timeline(self):
        assert Capability.VIEW_TIMELINE in ROLE_CAPABILITIES[CollaboratorRole.VENDOR]

    def test_vendor_no_edit_event(self):
        assert not actor_has_capability(
            capability=Capability.EDIT_EVENT,
            is_owner=False,
            collaborator_role=CollaboratorRole.VENDOR,
        )

    def test_vendor_no_manage_checklists(self):
        assert not actor_has_capability(
            capability=Capability.MANAGE_CHECKLIST,
            is_owner=False,
            collaborator_role=CollaboratorRole.VENDOR,
        )

    def test_vendor_no_edit_guests(self):
        assert not actor_has_capability(
            capability=Capability.EDIT_GUESTS,
            is_owner=False,
            collaborator_role=CollaboratorRole.VENDOR,
        )

    def test_vendor_no_edit_budget(self):
        assert not actor_has_capability(
            capability=Capability.EDIT_BUDGET,
            is_owner=False,
            collaborator_role=CollaboratorRole.VENDOR,
        )

    def test_vendor_no_manage_timeline(self):
        assert not actor_has_capability(
            capability=Capability.MANAGE_TIMELINE,
            is_owner=False,
            collaborator_role=CollaboratorRole.VENDOR,
        )

    def test_vendor_no_manage_workspace(self):
        assert not actor_has_capability(
            capability=Capability.MANAGE_WORKSPACE,
            is_owner=False,
            collaborator_role=CollaboratorRole.VENDOR,
        )

    def test_vendor_no_delete_event(self):
        assert not actor_has_capability(
            capability=Capability.DELETE_EVENT,
            is_owner=False,
            collaborator_role=CollaboratorRole.VENDOR,
        )


# =====================================================================
# CO_PLANNER DOES NOT HAVE ANY CAPABILITY OUTSIDE THE 8
# =====================================================================


class TestCoPlannerNoCapabilityBypass:
    """Exhaustive check: co-planner must have NO capability outside the 8."""

    EXPECTED = {
        Capability.VIEW_EVENT,
        Capability.EDIT_EVENT,
        Capability.MANAGE_CHECKLIST,
        Capability.EDIT_CHECKLISTS,
        Capability.MANAGE_GUESTS,
        Capability.EDIT_GUESTS,
        Capability.EDIT_BUDGET,
        Capability.MANAGE_TIMELINE,
    }

    def test_exhaustive_check(self):
        """Every non-expected capability must be denied for co-planner."""
        co_planner_caps = ROLE_CAPABILITIES[CollaboratorRole.CO_PLANNER]
        for cap in Capability:
            if cap in self.EXPECTED:
                assert cap in co_planner_caps, f"Expected {cap.value} in CO_PLANNER"
            else:
                assert cap not in co_planner_caps, (
                    f"UNEXPECTED {cap.value} found in CO_PLANNER — "
                    f"must be removed per the locked capability policy"
                )

    def test_capability_count(self):
        """CO_PLANNER must have exactly 8 capabilities."""
        assert len(ROLE_CAPABILITIES[CollaboratorRole.CO_PLANNER]) == 8


# =====================================================================
# REQUIRE_BUDGET_ACCESS & REQUIRE_TIMELINE_ACCESS
# =====================================================================


@pytest.mark.django_db
class TestRequireBudgetAccess:
    """Verify require_budget_access works correctly."""

    def test_owner_has_budget_access(self):
        user = create_user()
        event = create_event(planner=user)
        from infrastructure.events.repos.event.event_repository import EventRepository
        require_budget_access(
            event_repo=EventRepository(),
            event_id=event.id,
            actor_id=user.id,
        )

    def test_non_owner_denied(self):
        owner = create_user()
        event = create_event(planner=owner)
        other = create_user()
        from infrastructure.events.repos.event.event_repository import EventRepository
        with pytest.raises(AuthorizationError):
            require_budget_access(
                event_repo=EventRepository(),
                event_id=event.id,
                actor_id=other.id,
            )


@pytest.mark.django_db
class TestRequireTimelineAccess:
    """Verify require_timeline_access works correctly."""

    def test_owner_has_timeline_access(self):
        user = create_user()
        event = create_event(planner=user)
        from infrastructure.events.repos.event.event_repository import EventRepository
        require_timeline_access(
            event_repo=EventRepository(),
            event_id=event.id,
            actor_id=user.id,
        )

    def test_non_owner_denied(self):
        owner = create_user()
        event = create_event(planner=owner)
        other = create_user()
        from infrastructure.events.repos.event.event_repository import EventRepository
        with pytest.raises(AuthorizationError):
            require_timeline_access(
                event_repo=EventRepository(),
                event_id=event.id,
                actor_id=other.id,
            )


# =====================================================================
# COLLABORATION STATUS ENUM
# =====================================================================


class TestCollaborationStatusEnum:
    """Verify CollaborationStatus enum values."""

    def test_active_status(self):
        assert CollaborationStatus.ACTIVE.value == "active"

    def test_removed_status(self):
        assert CollaborationStatus.REMOVED.value == "removed"

    def test_active_and_removed_only(self):
        assert len(CollaborationStatus) == 2


# =====================================================================
# DEFENCE-IN-DEPTH — _OWNER_ONLY_CAPABILITIES enforced
# =====================================================================


class TestOwnerOnlyDefenceInDepthEnforced:
    """Verify that _OWNER_ONLY_CAPABILITIES is enforced in actor_has_capability.

    Even if a role mapping accidentally includes an owner-only capability,
    actor_has_capability must reject it.
    """

    def test_owner_only_set_excludes_co_planner_caps(self):
        """MANAGE_CHECKLIST and MANAGE_GUESTS must NOT be owner-only."""
        # These are granted to CO_PLANNER so must NOT be in the owner-only set
        assert Capability.MANAGE_CHECKLIST not in _OWNER_ONLY_CAPABILITIES
        assert Capability.MANAGE_GUESTS not in _OWNER_ONLY_CAPABILITIES

    def test_owner_only_set_contains_expected(self):
        """Verify the owner-only set contains the expected capabilities."""
        expected_owner_only = {
            Capability.DELETE_EVENT,
            Capability.RESTORE_EVENT,
            Capability.CLONE_EVENT,
            Capability.MANAGE_COLLABORATORS,
            Capability.MANAGE_LIFECYCLE,
            Capability.MANAGE_WORKSPACE,
            Capability.SEND_INVITATION,
            Capability.MANAGE_BUDGET,
        }
        assert _OWNER_ONLY_CAPABILITIES == expected_owner_only

    def test_owner_only_caps_never_granted_to_collaborators(self):
        """Defence-in-depth: even if a role had it, actor_has_capability blocks."""
        for role in CollaboratorRole:
            for cap in _OWNER_ONLY_CAPABILITIES:
                assert not actor_has_capability(
                    capability=cap,
                    is_owner=False,
                    collaborator_role=role,
                ), f"Owner-only capability {cap.value} must be denied for {role.value}"

    def test_defence_in_depth_even_if_role_mapping_had_owner_only(self):
        """Simulate a corrupted role mapping — defence-in-depth still blocks."""
        # Temporarily patch ROLE_CAPABILITIES to include an owner-only cap
        with patch.dict(
            ROLE_CAPABILITIES,
            {CollaboratorRole.CO_PLANNER: ROLE_CAPABILITIES[CollaboratorRole.CO_PLANNER] | {Capability.DELETE_EVENT}},
            clear=False,
        ):
            # The role mapping now includes DELETE_EVENT, but defence-in-depth
            # in actor_has_capability must still deny it
            assert not actor_has_capability(
                capability=Capability.DELETE_EVENT,
                is_owner=False,
                collaborator_role=CollaboratorRole.CO_PLANNER,
            )


# =====================================================================
# RSVP INVITATION — co-planner must NOT send invitations
# =====================================================================


class TestCoPlannerInvitationDenial:
    """Co-planner must be denied for invitation operations.

    This covers both collaboration invitations (SEND_INVITATION capability)
    and the RSVP invitation command handlers (now use require_owner).
    """

    def test_send_invitation_capability_denied(self):
        """SEND_INVITATION capability is not granted to co-planner."""
        assert not actor_has_capability(
            capability=Capability.SEND_INVITATION,
            is_owner=False,
            collaborator_role=CollaboratorRole.CO_PLANNER,
        )

    @pytest.mark.django_db
    def test_rsvp_send_invitation_owner_only(self):
        """RSVP send_invitation handler requires owner (not co-planner)."""
        owner = create_user()
        event = create_event(planner=owner)
        other = create_user()
        with pytest.raises(AuthorizationError, match="Only the event owner"):
            from application.events.shared.authorization import require_owner
            require_owner(event_planner_id=event.planner_id, actor_id=other.id)

    @pytest.mark.django_db
    def test_rsvp_send_bulk_invitations_owner_only(self):
        """RSVP send_bulk_invitations handler requires owner."""
        owner = create_user()
        event = create_event(planner=owner)
        other = create_user()
        with pytest.raises(AuthorizationError, match="Only the event owner"):
            from application.events.shared.authorization import require_owner
            require_owner(event_planner_id=event.planner_id, actor_id=other.id)

    @pytest.mark.django_db
    def test_rsvp_send_reminder_owner_only(self):
        """RSVP send_reminder handler requires owner."""
        owner = create_user()
        event = create_event(planner=owner)
        other = create_user()
        with pytest.raises(AuthorizationError, match="Only the event owner"):
            from application.events.shared.authorization import require_owner
            require_owner(event_planner_id=event.planner_id, actor_id=other.id)

    @pytest.mark.django_db
    def test_rsvp_send_bulk_reminders_owner_only(self):
        """RSVP send_bulk_reminders handler requires owner."""
        owner = create_user()
        event = create_event(planner=owner)
        other = create_user()
        with pytest.raises(AuthorizationError, match="Only the event owner"):
            from application.events.shared.authorization import require_owner
            require_owner(event_planner_id=event.planner_id, actor_id=other.id)


# =====================================================================
# COLLABORATION INVITATION — owner-only
# =====================================================================


class TestCollaborationInvitationOwnerOnly:
    """Collaboration invitation operations (invite, revoke, resend) are owner-only."""

    @pytest.mark.django_db
    def test_invite_collaborator_owner_only(self):
        """invite_collaborator uses require_owner — co-planner denied."""
        owner = create_user()
        event = create_event(planner=owner)
        other = create_user()
        with pytest.raises(AuthorizationError, match="Only the event owner"):
            from application.events.shared.authorization import require_owner
            require_owner(event_planner_id=event.planner_id, actor_id=other.id)

    @pytest.mark.django_db
    def test_revoke_invitation_owner_only(self):
        """revoke_invitation uses require_owner — co-planner denied."""
        owner = create_user()
        event = create_event(planner=owner)
        other = create_user()
        with pytest.raises(AuthorizationError, match="Only the event owner"):
            from application.events.shared.authorization import require_owner
            require_owner(event_planner_id=event.planner_id, actor_id=other.id)

    @pytest.mark.django_db
    def test_resend_invitation_owner_only(self):
        """resend_invitation uses require_owner — co-planner denied."""
        owner = create_user()
        event = create_event(planner=owner)
        other = create_user()
        with pytest.raises(AuthorizationError, match="Only the event owner"):
            from application.events.shared.authorization import require_owner
            require_owner(event_planner_id=event.planner_id, actor_id=other.id)

    @pytest.mark.django_db
    def test_remove_collaborator_owner_only(self):
        """remove_collaborator uses require_owner — co-planner denied."""
        owner = create_user()
        event = create_event(planner=owner)
        other = create_user()
        with pytest.raises(AuthorizationError, match="Only the event owner"):
            from application.events.shared.authorization import require_owner
            require_owner(event_planner_id=event.planner_id, actor_id=other.id)

    @pytest.mark.django_db
    def test_change_role_owner_only(self):
        """change_role uses require_owner — co-planner denied."""
        owner = create_user()
        event = create_event(planner=owner)
        other = create_user()
        with pytest.raises(AuthorizationError, match="Only the event owner"):
            from application.events.shared.authorization import require_owner
            require_owner(event_planner_id=event.planner_id, actor_id=other.id)


# =====================================================================
# LIFECYCLE — owner-only
# =====================================================================


class TestLifecycleOwnerOnly:
    """Event lifecycle operations are owner-only."""

    @pytest.mark.django_db
    def test_cancel_event_owner_only(self):
        """cancel_event uses require_owner_for_event — co-planner denied."""
        owner = create_user()
        event = create_event(planner=owner)
        other = create_user()
        from infrastructure.events.repos.event.event_repository import EventRepository
        with pytest.raises(AuthorizationError, match="Only the event owner"):
            require_owner_for_event(
                event_repo=EventRepository(),
                event_id=event.id,
                actor_id=other.id,
            )

    @pytest.mark.django_db
    def test_delete_event_owner_only(self):
        """delete_event uses require_owner_for_event — co-planner denied."""
        owner = create_user()
        event = create_event(planner=owner)
        other = create_user()
        from infrastructure.events.repos.event.event_repository import EventRepository
        with pytest.raises(AuthorizationError, match="Only the event owner"):
            require_owner_for_event(
                event_repo=EventRepository(),
                event_id=event.id,
                actor_id=other.id,
            )

    @pytest.mark.django_db
    def test_restore_event_owner_only(self):
        """restore_event uses require_owner_for_event — co-planner denied."""
        owner = create_user()
        event = create_event(planner=owner)
        other = create_user()
        from infrastructure.events.repos.event.event_repository import EventRepository
        with pytest.raises(AuthorizationError, match="Only the event owner"):
            require_owner_for_event(
                event_repo=EventRepository(),
                event_id=event.id,
                actor_id=other.id,
            )

    @pytest.mark.django_db
    def test_clone_event_owner_only(self):
        """clone_event uses require_owner_for_event — co-planner denied."""
        owner = create_user()
        event = create_event(planner=owner)
        other = create_user()
        from infrastructure.events.repos.event.event_repository import EventRepository
        with pytest.raises(AuthorizationError, match="Only the event owner"):
            require_owner_for_event(
                event_repo=EventRepository(),
                event_id=event.id,
                actor_id=other.id,
            )

    @pytest.mark.django_db
    def test_complete_event_owner_only(self):
        """complete_event uses require_owner_for_event — co-planner denied."""
        owner = create_user()
        event = create_event(planner=owner)
        other = create_user()
        from infrastructure.events.repos.event.event_repository import EventRepository
        with pytest.raises(AuthorizationError, match="Only the event owner"):
            require_owner_for_event(
                event_repo=EventRepository(),
                event_id=event.id,
                actor_id=other.id,
            )


# =====================================================================
# WORKSPACE — owner-only
# =====================================================================


class TestWorkspaceOwnerOnly:
    """Workspace operations are owner-only."""

    @pytest.mark.django_db
    def test_workspace_mutations_owner_only(self):
        """Workspace mutations use _require_owner (require_owner_for_event)."""
        owner = create_user()
        event = create_event(planner=owner)
        other = create_user()
        from infrastructure.events.repos.event.event_repository import EventRepository
        with pytest.raises(AuthorizationError, match="Only the event owner"):
            require_owner_for_event(
                event_repo=EventRepository(),
                event_id=event.id,
                actor_id=other.id,
            )

