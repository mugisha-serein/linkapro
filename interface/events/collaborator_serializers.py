from rest_framework import serializers

from interface.events.models import EventCollaborator
from interface.events.models.collaboration import CollaboratorInvitation


class EventCollaboratorSerializer(serializers.ModelSerializer):
    user_email = serializers.EmailField(source="user.email", read_only=True)
    user_name = serializers.SerializerMethodField()
    invited_by_email = serializers.EmailField(
        source="invited_by.email", read_only=True, default=None
    )

    class Meta:
        model = EventCollaborator
        fields = [
            "id",
            "event_id",
            "user",
            "user_email",
            "user_name",
            "role",
            "vendor_profile",
            "invited_by",
            "invited_by_email",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id", "event_id", "invited_by",
            "role", "vendor_profile",
            "created_at", "updated_at",
        ]

    def get_user_name(self, obj):
        parts = filter(None, (obj.user.first_name, obj.user.last_name))
        return " ".join(parts).strip() or obj.user.email


class InviteCollaboratorSerializer(serializers.Serializer):
    email = serializers.EmailField(help_text="Email of the user to invite")
    role = serializers.ChoiceField(
        choices=EventCollaborator.Role.choices,
        default=EventCollaborator.Role.CO_PLANNER,
    )
    vendor_profile_id = serializers.UUIDField(
        required=False,
        allow_null=True,
        help_text="Required for vendor role",
    )


class CollaboratorInvitationSerializer(serializers.ModelSerializer):
    """Read-only serializer for collaboration invitations."""

    inviter_email = serializers.EmailField(source="inviter.email", read_only=True)
    invitee_email = serializers.EmailField(source="invitee.email", read_only=True)

    class Meta:
        model = CollaboratorInvitation
        fields = [
            "id",
            "event_id",
            "inviter",
            "inviter_email",
            "invitee",
            "invitee_email",
            "role",
            "vendor_profile",
            "status",
            "expires_at",
            "accepted_at",
            "declined_at",
            "revoked_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "event_id",
            "inviter",
            "invitee",
            "role",
            "vendor_profile",
            "status",
            "expires_at",
            "accepted_at",
            "declined_at",
            "revoked_at",
            "created_at",
            "updated_at",
        ]
