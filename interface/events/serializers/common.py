"""Shared serializer infrastructure — mass-assignment protection.

Every write serializer MUST either:
  1. Reference PROTECTED_FIELDS and call _reject_protected_fields(), or
  2. Define its own protection set.
"""

from rest_framework import serializers


def _reject_protected_fields(validated_data, initial_data, protected_fields):
    """Check for protected fields in the raw request data.

    Raises ValidationError if any protected field is present.
    This prevents mass assignment attacks where a client sends
    fields like inviter_id, planner_id, status, etc.
    """
    violations = protected_fields & set(initial_data.keys())
    if violations:
        raise serializers.ValidationError(
            {field: ["This field cannot be set by the client."]
             for field in sorted(violations)}
        )


# Global set of fields that are NEVER accepted from client input.
PROTECTED_FIELDS = frozenset({
    # Ownership and identity
    "inviter_id",
    "planner_id",
    "owner_id",
    "event_id",          # derived from URL
    "user_id",           # derived from authenticated user
    "invitee_id",        # derived from email lookup
    # Status (server-managed lifecycle)
    "status",
    "is_active",
    "collaboration_status",
    # Timestamps (server-managed)
    "accepted_at",
    "declined_at",
    "revoked_at",
    "created_at",
    "updated_at",
    "activated_at",
    "removed_at",
    "completed_at",
    # Security
    "token",
    "token_hash",
    "rsvp_token",
    # Internal IDs
    "id",
    "uuid",
    # Soft delete
    "is_deleted",
    "deleted_at",
})
