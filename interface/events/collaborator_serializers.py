from rest_framework import serializers

from interface.events.models import EventCollaborator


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
        read_only_fields = ["id", "event_id", "invited_by", "created_at", "updated_at"]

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
        help_text="Required for vendor_read role",
    )
