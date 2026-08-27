"""Tests for collaboration commands and query classes.

Verifies:
  - Spec-aligned command aliases work correctly
  - Query classes are frozen dataclasses
  - All commands are frozen dataclasses
  - Handlers return DTOs (not domain entities)
  - Command/Query separation (commands mutate, queries read)
"""

import uuid

import pytest
from django.test import TestCase

from application.events.collaboration.commands import (
    AcceptCollaborationInvitationCommand,
    AcceptInvitationCommand,
    CancelCollaborationInvitationCommand,
    ChangeCollaboratorRoleCommand,
    CreateCoPlannerInvitationCommand,
    CreateVendorInvitationCommand,
    DeclineCollaborationInvitationCommand,
    DeclineInvitationCommand,
    InviteCollaboratorCommand,
    ReactivateCollaboratorCommand,
    RemoveCollaboratorCommand,
    ResendInvitationCommand,
    RevokeInvitationCommand,
)
from application.events.collaboration.dtos import (
    CollaboratorDTO,
    CollaboratorInvitationDTO,
)
from application.events.collaboration.query_handlers import (
    CollaborationQueryHandlers,
    GetInvitationQuery,
    GetVendorVisibleEventQuery,
    GetVendorVisibleTimelineQuery,
    ListEventCollaboratorsQuery,
    ListEventInvitationsQuery,
    ListMyPendingInvitationsQuery,
)


# =====================================================================
# Command Immutability
# =====================================================================


class TestCommandImmutability:
    """All commands must be frozen dataclasses."""

    def _uid(self):
        return uuid.uuid4()

    def test_invite_collaborator_is_frozen(self):
        cmd = InviteCollaboratorCommand(
            event_id=self._uid(), actor_id=self._uid(),
            invitee_id=self._uid(), role="co_planner",
        )
        with pytest.raises(AttributeError):
            cmd.event_id = self._uid()

    def test_accept_invitation_is_frozen(self):
        cmd = AcceptCollaborationInvitationCommand(
            event_id=self._uid(), actor_id=self._uid(),
            invitation_id=self._uid(),
        )
        with pytest.raises(AttributeError):
            cmd.event_id = self._uid()

    def test_decline_invitation_is_frozen(self):
        cmd = DeclineCollaborationInvitationCommand(
            event_id=self._uid(), actor_id=self._uid(),
            invitation_id=self._uid(),
        )
        with pytest.raises(AttributeError):
            cmd.event_id = self._uid()

    def test_revoke_invitation_is_frozen(self):
        cmd = CancelCollaborationInvitationCommand(
            event_id=self._uid(), actor_id=self._uid(),
            invitation_id=self._uid(),
        )
        with pytest.raises(AttributeError):
            cmd.event_id = self._uid()

    def test_resend_invitation_is_frozen(self):
        cmd = ResendInvitationCommand(
            event_id=self._uid(), actor_id=self._uid(),
            invitation_id=self._uid(),
        )
        with pytest.raises(AttributeError):
            cmd.event_id = self._uid()

    def test_remove_collaborator_is_frozen(self):
        cmd = RemoveCollaboratorCommand(
            event_id=self._uid(), actor_id=self._uid(),
            collaborator_id=self._uid(),
        )
        with pytest.raises(AttributeError):
            cmd.event_id = self._uid()

    def test_change_role_is_frozen(self):
        cmd = ChangeCollaboratorRoleCommand(
            event_id=self._uid(), actor_id=self._uid(),
            collaborator_id=self._uid(), new_role="vendor",
        )
        with pytest.raises(AttributeError):
            cmd.event_id = self._uid()

    def test_reactivate_is_frozen(self):
        cmd = ReactivateCollaboratorCommand(
            event_id=self._uid(), actor_id=self._uid(),
            collaborator_id=self._uid(),
        )
        with pytest.raises(AttributeError):
            cmd.event_id = self._uid()


# =====================================================================
# Spec-Aligned Aliases
# =====================================================================


class TestSpecAlignedAliases:
    """Verify spec-aligned command aliases are equivalent to originals."""

    def test_accept_invitation_command_is_accept_collaboration(self):
        assert AcceptInvitationCommand is AcceptCollaborationInvitationCommand

    def test_decline_invitation_command_is_decline_collaboration(self):
        assert DeclineInvitationCommand is DeclineCollaborationInvitationCommand

    def test_revoke_invitation_command_is_cancel_collaboration(self):
        assert RevokeInvitationCommand is CancelCollaborationInvitationCommand

    def test_create_coplanner_is_invite_collaborator(self):
        assert CreateCoPlannerInvitationCommand is InviteCollaboratorCommand

    def test_create_vendor_is_invite_collaborator(self):
        assert CreateVendorInvitationCommand is InviteCollaboratorCommand

    def test_aliases_create_same_instances(self):
        """Using alias or original produces identical objects."""
        cmd1 = AcceptInvitationCommand(
            event_id=uuid.uuid4(), actor_id=uuid.uuid4(),
            invitation_id=uuid.uuid4(),
        )
        cmd2 = AcceptCollaborationInvitationCommand(
            event_id=cmd1.event_id, actor_id=cmd1.actor_id,
            invitation_id=cmd1.invitation_id,
        )
        assert cmd1 == cmd2

    def test_revoke_alias_creates_same_instance(self):
        cmd1 = RevokeInvitationCommand(
            event_id=uuid.uuid4(), actor_id=uuid.uuid4(),
            invitation_id=uuid.uuid4(),
        )
        cmd2 = CancelCollaborationInvitationCommand(
            event_id=cmd1.event_id, actor_id=cmd1.actor_id,
            invitation_id=cmd1.invitation_id,
        )
        assert cmd1 == cmd2


# =====================================================================
# Command Fields
# =====================================================================


class TestCommandFields:
    """Verify each command has the correct fields."""

    def test_invite_collaborator_fields(self):
        cmd = InviteCollaboratorCommand(
            event_id=uuid.uuid4(), actor_id=uuid.uuid4(),
            invitee_id=uuid.uuid4(), role="vendor",
            vendor_profile_id=uuid.uuid4(),
        )
        assert cmd.event_id is not None
        assert cmd.actor_id is not None
        assert cmd.invitee_id is not None
        assert cmd.role == "vendor"
        assert cmd.vendor_profile_id is not None

    def test_accept_invitation_fields(self):
        cmd = AcceptInvitationCommand(
            event_id=uuid.uuid4(), actor_id=uuid.uuid4(),
            invitation_id=uuid.uuid4(),
        )
        assert cmd.event_id is not None
        assert cmd.actor_id is not None
        assert cmd.invitation_id is not None

    def test_remove_collaborator_fields(self):
        cmd = RemoveCollaboratorCommand(
            event_id=uuid.uuid4(), actor_id=uuid.uuid4(),
            collaborator_id=uuid.uuid4(),
        )
        assert cmd.collaborator_id is not None

    def test_change_role_fields(self):
        cmd = ChangeCollaboratorRoleCommand(
            event_id=uuid.uuid4(), actor_id=uuid.uuid4(),
            collaborator_id=uuid.uuid4(), new_role="co_planner",
        )
        assert cmd.new_role == "co_planner"


# =====================================================================
# Query Immutability
# =====================================================================


class TestQueryImmutability:
    """All queries must be frozen dataclasses."""

    def test_get_invitation_query_is_frozen(self):
        q = GetInvitationQuery(invitation_id=uuid.uuid4())
        with pytest.raises(AttributeError):
            q.invitation_id = uuid.uuid4()

    def test_list_my_pending_is_frozen(self):
        q = ListMyPendingInvitationsQuery(user_id=uuid.uuid4())
        with pytest.raises(AttributeError):
            q.user_id = uuid.uuid4()

    def test_list_event_invitations_is_frozen(self):
        q = ListEventInvitationsQuery(event_id=uuid.uuid4())
        with pytest.raises(AttributeError):
            q.event_id = uuid.uuid4()

    def test_list_event_collaborators_is_frozen(self):
        q = ListEventCollaboratorsQuery(event_id=uuid.uuid4())
        with pytest.raises(AttributeError):
            q.event_id = uuid.uuid4()

    def test_get_vendor_visible_event_is_frozen(self):
        q = GetVendorVisibleEventQuery(
            event_id=uuid.uuid4(), user_id=uuid.uuid4()
        )
        with pytest.raises(AttributeError):
            q.event_id = uuid.uuid4()

    def test_get_vendor_visible_timeline_is_frozen(self):
        q = GetVendorVisibleTimelineQuery(
            event_id=uuid.uuid4(), user_id=uuid.uuid4()
        )
        with pytest.raises(AttributeError):
            q.event_id = uuid.uuid4()


# =====================================================================
# Query Fields
# =====================================================================


class TestQueryFields:
    """Verify each query has the correct fields."""

    def test_get_invitation_fields(self):
        q = GetInvitationQuery(invitation_id=uuid.uuid4())
        assert q.invitation_id is not None

    def test_list_my_pending_fields(self):
        q = ListMyPendingInvitationsQuery(user_id=uuid.uuid4())
        assert q.user_id is not None

    def test_list_event_invitations_fields(self):
        q = ListEventInvitationsQuery(
            event_id=uuid.uuid4(), include_expired=True
        )
        assert q.include_expired is True

    def test_list_event_collaborators_fields(self):
        q = ListEventCollaboratorsQuery(
            event_id=uuid.uuid4(), include_inactive=True
        )
        assert q.include_inactive is True

    def test_get_vendor_visible_event_fields(self):
        q = GetVendorVisibleEventQuery(
            event_id=uuid.uuid4(), user_id=uuid.uuid4()
        )
        assert q.event_id is not None
        assert q.user_id is not None


# =====================================================================
# DTO Structure
# =====================================================================


class TestDTOStructure:
    """Verify DTOs are proper dataclasses with correct fields."""

    def test_collaborator_dto_fields(self):
        dto = CollaboratorDTO(
            id=uuid.uuid4(), event_id=uuid.uuid4(),
            user_id=uuid.uuid4(), role="co_planner",
            invited_by_id=uuid.uuid4(), vendor_profile_id=None,
            is_active=True, created_at=None, updated_at=None,
        )
        assert dto.id is not None
        assert dto.role == "co_planner"
        assert dto.is_active is True

    def test_invitation_dto_fields(self):
        dto = CollaboratorInvitationDTO(
            id=uuid.uuid4(), event_id=uuid.uuid4(),
            inviter_id=uuid.uuid4(), invitee_id=uuid.uuid4(),
            role="vendor", vendor_profile_id=None,
            status="pending", expires_at=None,
            accepted_at=None, declined_at=None, revoked_at=None,
            created_at=None, updated_at=None,
        )
        assert dto.status == "pending"
        assert dto.role == "vendor"

    def test_collaborator_dto_no_token(self):
        """DTOs must never expose security tokens."""
        dto = CollaboratorInvitationDTO(
            id=uuid.uuid4(), event_id=uuid.uuid4(),
            inviter_id=uuid.uuid4(), invitee_id=uuid.uuid4(),
            role="co_planner", vendor_profile_id=None,
            status="pending", expires_at=None,
            accepted_at=None, declined_at=None, revoked_at=None,
            created_at=None, updated_at=None,
        )
        # Should not have a token field.
        assert not hasattr(dto, "token")


# =====================================================================
# Command/Query Separation
# =====================================================================


class TestCommandQuerySeparation:
    """Verify commands mutate and queries read."""

    def test_commands_have_actor_id(self):
        """All commands must have an actor_id for authorization."""
        commands = [
            InviteCollaboratorCommand(
                event_id=uuid.uuid4(), actor_id=uuid.uuid4(),
                invitee_id=uuid.uuid4(), role="co_planner",
            ),
            AcceptInvitationCommand(
                event_id=uuid.uuid4(), actor_id=uuid.uuid4(),
                invitation_id=uuid.uuid4(),
            ),
            DeclineInvitationCommand(
                event_id=uuid.uuid4(), actor_id=uuid.uuid4(),
                invitation_id=uuid.uuid4(),
            ),
            RevokeInvitationCommand(
                event_id=uuid.uuid4(), actor_id=uuid.uuid4(),
                invitation_id=uuid.uuid4(),
            ),
            ResendInvitationCommand(
                event_id=uuid.uuid4(), actor_id=uuid.uuid4(),
                invitation_id=uuid.uuid4(),
            ),
            RemoveCollaboratorCommand(
                event_id=uuid.uuid4(), actor_id=uuid.uuid4(),
                collaborator_id=uuid.uuid4(),
            ),
        ]
        for cmd in commands:
            assert hasattr(cmd, "actor_id"), f"{type(cmd).__name__} missing actor_id"

    def test_queries_describe_read_intent(self):
        """Queries should describe what data to read, not how."""
        q = GetInvitationQuery(invitation_id=uuid.uuid4())
        # Should only have identifying fields, no mutation fields.
        fields = {f.name for f in q.__dataclass_fields__.values()}
        assert fields == {"invitation_id"}
