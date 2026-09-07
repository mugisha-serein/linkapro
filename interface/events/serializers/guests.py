"""Guest API input serializers.

Preserves: guest field validation, protected fields, PII handling,
authorization boundaries.  Ownership must come from trusted actor_id wiring.
"""

from rest_framework import serializers

from application.events.guests.commands import AddGuestCommand
from interface.events.models import GuestEntry
from interface.events.serializers.common import PROTECTED_FIELDS, _reject_protected_fields


class AddGuestSerializer(serializers.Serializer):
    full_name = serializers.CharField(max_length=200)
    email = serializers.EmailField(required=False, allow_blank=True, allow_null=True)
    phone = serializers.CharField(
        max_length=30, required=False, allow_blank=True, allow_null=True
    )
    dietary_restrictions = serializers.ListField(
        child=serializers.CharField(),
        required=False,
        allow_empty=True,
        default=list,
    )
    plus_one = serializers.BooleanField(required=False, default=False)
    notes = serializers.CharField(required=False, allow_blank=True, allow_null=True)

    def to_command(self, event_id, actor_id=None):
        return AddGuestCommand(
            event_id=event_id,
            actor_id=actor_id,
            full_name=self.validated_data["full_name"],
            email=self.validated_data.get("email"),
            phone=self.validated_data.get("phone"),
            dietary_restrictions=self.validated_data.get("dietary_restrictions", []),
            plus_one=self.validated_data.get("plus_one", False),
            notes=self.validated_data.get("notes"),
        )


class UpdateGuestSerializer(serializers.Serializer):
    full_name = serializers.CharField(max_length=200, required=False)
    email = serializers.EmailField(required=False, allow_blank=True, allow_null=True)
    phone = serializers.CharField(
        max_length=30, required=False, allow_blank=True, allow_null=True
    )
    rsvp_status = serializers.ChoiceField(
        choices=GuestEntry.RSVPStatus.choices, required=False
    )
    dietary_restrictions = serializers.ListField(
        child=serializers.CharField(),
        required=False,
        allow_empty=True,
    )
    plus_one = serializers.BooleanField(required=False)
    table_assignment = serializers.CharField(
        max_length=50, required=False, allow_blank=True, allow_null=True
    )
    notes = serializers.CharField(required=False, allow_blank=True, allow_null=True)

    PROTECTED_FIELDS = PROTECTED_FIELDS

    def validate(self, attrs):
        _reject_protected_fields(attrs, self.initial_data, self.PROTECTED_FIELDS)
        return attrs
