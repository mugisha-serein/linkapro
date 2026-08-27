"""Mass assignment protection tests.

Verifies that invitation and collaboration serializers reject or
ignore protected fields that must never be set by clients:

  - inviter_id, planner_id, owner_id
  - event ownership
  - invitation/collaboration status
  - role (when determined by the operation)
  - accepted_at, declined_at, revoked_at
  - created_at, updated_at
  - internal IDs
  - security tokens
"""

import pytest
from rest_framework import serializers
from rest_framework.test import APIRequestFactory

from interface.events.collaborator_serializers import (
    CollaboratorInvitationSerializer,
    EventCollaboratorSerializer,
    InviteCollaboratorSerializer,
)
from interface.events.serializers import (
    PROTECTED_FIELDS,
    AddBudgetLineSerializer,
    AddChecklistItemSerializer,
    AddGuestSerializer,
    AddTimelineBlockSerializer,
    CreateChecklistSerializer,
    CreateEventSerializer,
    UpdateChecklistItemSerializer,
    UpdateChecklistSerializer,
    UpdateEventSerializer,
    UpdateGuestSerializer,
    UpdateTimelineBlockSerializer,
    _reject_protected_fields,
)


# =====================================================================
# PROTECTED_FIELDS Constant
# =====================================================================


class TestProtectedFieldsConstant:
    """Verify the global PROTECTED_FIELDS set is comprehensive."""

    def test_contains_inviter_id(self):
        assert "inviter_id" in PROTECTED_FIELDS

    def test_contains_planner_id(self):
        assert "planner_id" in PROTECTED_FIELDS

    def test_contains_owner_id(self):
        assert "owner_id" in PROTECTED_FIELDS

    def test_contains_event_id(self):
        assert "event_id" in PROTECTED_FIELDS

    def test_contains_user_id(self):
        assert "user_id" in PROTECTED_FIELDS

    def test_contains_invitee_id(self):
        assert "invitee_id" in PROTECTED_FIELDS

    def test_contains_status(self):
        assert "status" in PROTECTED_FIELDS

    def test_contains_is_active(self):
        assert "is_active" in PROTECTED_FIELDS

    def test_contains_accepted_at(self):
        assert "accepted_at" in PROTECTED_FIELDS

    def test_contains_declined_at(self):
        assert "declined_at" in PROTECTED_FIELDS

    def test_contains_revoked_at(self):
        assert "revoked_at" in PROTECTED_FIELDS

    def test_contains_created_at(self):
        assert "created_at" in PROTECTED_FIELDS

    def test_contains_updated_at(self):
        assert "updated_at" in PROTECTED_FIELDS

    def test_contains_token(self):
        assert "token" in PROTECTED_FIELDS

    def test_contains_id(self):
        assert "id" in PROTECTED_FIELDS

    def test_contains_is_deleted(self):
        assert "is_deleted" in PROTECTED_FIELDS

    def test_contains_deleted_at(self):
        assert "deleted_at" in PROTECTED_FIELDS

    def test_is_frozenset(self):
        assert isinstance(PROTECTED_FIELDS, frozenset)

    def test_has_at_least_20_fields(self):
        assert len(PROTECTED_FIELDS) >= 20


# =====================================================================
# _reject_protected_fields Helper
# =====================================================================


class TestRejectProtectedFields:
    """Verify the _reject_protected_fields helper."""

    def test_rejects_protected_field(self):
        with pytest.raises(serializers.ValidationError) as exc_info:
            _reject_protected_fields(
                validated_data={"name": "test"},
                initial_data={"name": "test", "inviter_id": "abc"},
                protected_fields=frozenset({"inviter_id"}),
            )
        assert "inviter_id" in exc_info.value.detail

    def test_allows_non_protected_field(self):
        # Should not raise.
        _reject_protected_fields(
            validated_data={"name": "test"},
            initial_data={"name": "test"},
            protected_fields=frozenset({"inviter_id"}),
        )

    def test_rejects_multiple_protected_fields(self):
        with pytest.raises(serializers.ValidationError) as exc_info:
            _reject_protected_fields(
                validated_data={},
                initial_data={"inviter_id": "x", "planner_id": "y", "status": "z"},
                protected_fields=frozenset({"inviter_id", "planner_id", "status"}),
            )
        assert "inviter_id" in exc_info.value.detail
        assert "planner_id" in exc_info.value.detail
        assert "status" in exc_info.value.detail


# =====================================================================
# InviteCollaboratorSerializer
# =====================================================================


class TestInviteCollaboratorSerializer:
    """Verify InviteCollaboratorSerializer only accepts safe fields."""

    def test_accepts_email_and_role(self):
        s = InviteCollaboratorSerializer(
            data={"email": "test@example.com", "role": "co_planner"}
        )
        assert s.is_valid()

    def test_rejects_inviter_id(self):
        s = InviteCollaboratorSerializer(
            data={"email": "test@example.com", "inviter_id": "abc"}
        )
        # inviter_id is not a declared field, so it's ignored.
        assert s.is_valid()
        assert "inviter_id" not in s.validated_data

    def test_rejects_event_id(self):
        s = InviteCollaboratorSerializer(
            data={"email": "test@example.com", "event_id": "abc"}
        )
        assert s.is_valid()
        assert "event_id" not in s.validated_data

    def test_rejects_status(self):
        s = InviteCollaboratorSerializer(
            data={"email": "test@example.com", "status": "accepted"}
        )
        assert s.is_valid()
        assert "status" not in s.validated_data

    def test_only_exposes_three_fields(self):
        s = InviteCollaboratorSerializer()
        assert set(s.fields.keys()) == {"email", "role", "vendor_profile_id"}


# =====================================================================
# CollaboratorInvitationSerializer (read-only)
# =====================================================================


class TestCollaboratorInvitationSerializer:
    """Verify CollaboratorInvitationSerializer is read-only."""

    def test_role_is_read_only(self):
        s = CollaboratorInvitationSerializer()
        assert s.fields["role"].read_only is True

    def test_status_is_read_only(self):
        s = CollaboratorInvitationSerializer()
        assert s.fields["status"].read_only is True

    def test_inviter_is_read_only(self):
        s = CollaboratorInvitationSerializer()
        assert s.fields["inviter"].read_only is True

    def test_invitee_is_read_only(self):
        s = CollaboratorInvitationSerializer()
        assert s.fields["invitee"].read_only is True

    def test_event_id_is_read_only(self):
        s = CollaboratorInvitationSerializer()
        assert s.fields["event_id"].read_only is True

    def test_token_not_in_fields(self):
        s = CollaboratorInvitationSerializer()
        assert "token" not in s.fields

    def test_accepted_at_is_read_only(self):
        s = CollaboratorInvitationSerializer()
        assert s.fields["accepted_at"].read_only is True

    def test_declined_at_is_read_only(self):
        s = CollaboratorInvitationSerializer()
        assert s.fields["declined_at"].read_only is True

    def test_revoked_at_is_read_only(self):
        s = CollaboratorInvitationSerializer()
        assert s.fields["revoked_at"].read_only is True


# =====================================================================
# EventCollaboratorSerializer (read-only)
# =====================================================================


class TestEventCollaboratorSerializer:
    """Verify EventCollaboratorSerializer is read-only."""

    def test_role_is_read_only(self):
        s = EventCollaboratorSerializer()
        assert s.fields["role"].read_only is True

    def test_vendor_profile_is_read_only(self):
        s = EventCollaboratorSerializer()
        assert s.fields["vendor_profile"].read_only is True

    def test_event_id_is_read_only(self):
        s = EventCollaboratorSerializer()
        assert s.fields["event_id"].read_only is True

    def test_invited_by_is_read_only(self):
        s = EventCollaboratorSerializer()
        assert s.fields["invited_by"].read_only is True


# =====================================================================
# UpdateChecklistItemSerializer
# =====================================================================


class TestUpdateChecklistItemSerializer:
    """Verify UpdateChecklistItemSerializer rejects protected fields."""

    def test_accepts_description(self):
        s = UpdateChecklistItemSerializer(data={"description": "new desc"})
        assert s.is_valid()

    def test_rejects_event_id(self):
        s = UpdateChecklistItemSerializer(
            data={"description": "test", "event_id": "abc"}
        )
        assert not s.is_valid()
        assert "event_id" in s.errors

    def test_rejects_id(self):
        s = UpdateChecklistItemSerializer(
            data={"description": "test", "id": "abc"}
        )
        assert not s.is_valid()
        assert "id" in s.errors

    def test_rejects_created_at(self):
        s = UpdateChecklistItemSerializer(
            data={"description": "test", "created_at": "2024-01-01"}
        )
        assert not s.is_valid()
        assert "created_at" in s.errors

    def test_rejects_planner_id(self):
        s = UpdateChecklistItemSerializer(
            data={"description": "test", "planner_id": "abc"}
        )
        assert not s.is_valid()
        assert "planner_id" in s.errors


# =====================================================================
# UpdateGuestSerializer
# =====================================================================


class TestUpdateGuestSerializer:
    """Verify UpdateGuestSerializer rejects protected fields."""

    def test_accepts_full_name(self):
        s = UpdateGuestSerializer(data={"full_name": "John"})
        assert s.is_valid()

    def test_rejects_event_id(self):
        s = UpdateGuestSerializer(
            data={"full_name": "John", "event_id": "abc"}
        )
        assert not s.is_valid()
        assert "event_id" in s.errors

    def test_rejects_id(self):
        s = UpdateGuestSerializer(
            data={"full_name": "John", "id": "abc"}
        )
        assert not s.is_valid()
        assert "id" in s.errors

    def test_rejects_created_at(self):
        s = UpdateGuestSerializer(
            data={"full_name": "John", "created_at": "2024-01-01"}
        )
        assert not s.is_valid()
        assert "created_at" in s.errors


# =====================================================================
# UpdateTimelineBlockSerializer
# =====================================================================


class TestUpdateTimelineBlockSerializer:
    """Verify UpdateTimelineBlockSerializer rejects protected fields."""

    def test_accepts_title(self):
        s = UpdateTimelineBlockSerializer(data={"title": "New Title"})
        assert s.is_valid()

    def test_rejects_event_id(self):
        s = UpdateTimelineBlockSerializer(
            data={"title": "Test", "event_id": "abc"}
        )
        assert not s.is_valid()
        assert "event_id" in s.errors

    def test_rejects_id(self):
        s = UpdateTimelineBlockSerializer(
            data={"title": "Test", "id": "abc"}
        )
        assert not s.is_valid()
        assert "id" in s.errors


# =====================================================================
# CreateChecklistSerializer
# =====================================================================


class TestCreateChecklistSerializer:
    """Verify CreateChecklistSerializer rejects protected fields."""

    def test_accepts_valid_data(self):
        s = CreateChecklistSerializer(
            data={"name": "Test", "due_date": "2025-12-31"}
        )
        assert s.is_valid()

    def test_rejects_event_id(self):
        s = CreateChecklistSerializer(
            data={"name": "Test", "due_date": "2025-12-31", "event_id": "abc"}
        )
        assert not s.is_valid()
        assert "event_id" in s.errors

    def test_rejects_planner_id(self):
        s = CreateChecklistSerializer(
            data={"name": "Test", "due_date": "2025-12-31", "planner_id": "abc"}
        )
        assert not s.is_valid()
        assert "planner_id" in s.errors

    def test_rejects_status(self):
        s = CreateChecklistSerializer(
            data={"name": "Test", "due_date": "2025-12-31", "status": "completed"}
        )
        assert not s.is_valid()
        assert "status" in s.errors

    def test_rejects_id(self):
        s = CreateChecklistSerializer(
            data={"name": "Test", "due_date": "2025-12-31", "id": "abc"}
        )
        assert not s.is_valid()
        assert "id" in s.errors


# =====================================================================
# UpdateChecklistSerializer
# =====================================================================


class TestUpdateChecklistSerializer:
    """Verify UpdateChecklistSerializer rejects protected fields."""

    def test_accepts_name(self):
        s = UpdateChecklistSerializer(data={"name": "Updated"})
        assert s.is_valid()

    def test_rejects_event_id(self):
        s = UpdateChecklistSerializer(
            data={"name": "Test", "event_id": "abc"}
        )
        assert not s.is_valid()
        assert "event_id" in s.errors

    def test_rejects_status(self):
        s = UpdateChecklistSerializer(
            data={"name": "Test", "status": "completed"}
        )
        assert not s.is_valid()
        assert "status" in s.errors

    def test_rejects_completed_at(self):
        s = UpdateChecklistSerializer(
            data={"name": "Test", "completed_at": "2024-01-01"}
        )
        assert not s.is_valid()
        assert "completed_at" in s.errors


# =====================================================================
# Write serializers should not expose protected fields
# =====================================================================


class TestWriteSerializersFieldExposure:
    """Verify write serializers don't declare protected fields."""

    def test_add_budget_line_no_event_id(self):
        s = AddBudgetLineSerializer()
        assert "event_id" not in s.fields

    def test_add_guest_no_event_id(self):
        s = AddGuestSerializer()
        assert "event_id" not in s.fields

    def test_add_timeline_block_no_event_id(self):
        s = AddTimelineBlockSerializer()
        assert "event_id" not in s.fields

    def test_add_checklist_item_no_event_id(self):
        s = AddChecklistItemSerializer()
        assert "event_id" not in s.fields

    def test_create_event_no_planner_id(self):
        s = CreateEventSerializer()
        assert "planner_id" not in s.fields
        assert "owner_id" not in s.fields

    def test_update_event_no_planner_id(self):
        s = UpdateEventSerializer()
        assert "planner_id" not in s.fields
        assert "owner_id" not in s.fields
        assert "id" not in s.fields
