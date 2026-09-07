"""Timeline block API input serializers.

Preserves: date/time fields, ordering, event scoping, protected fields,
command mapping.  State transitions remain in Domain/Application.
"""

from rest_framework import serializers

from application.events.timeline.commands import AddTimelineBlockCommand
from interface.events.serializers.common import PROTECTED_FIELDS, _reject_protected_fields


class AddTimelineBlockSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=200)
    start_time = serializers.DateTimeField()
    end_time = serializers.DateTimeField()
    description = serializers.CharField(
        required=False, allow_blank=True, allow_null=True
    )
    location = serializers.CharField(
        max_length=300, required=False, allow_blank=True, allow_null=True)

    def to_command(self, event_id, actor_id=None):
        return AddTimelineBlockCommand(
            event_id=event_id,
            actor_id=actor_id,
            title=self.validated_data["title"],
            start_time=self.validated_data["start_time"],
            end_time=self.validated_data["end_time"],
            description=self.validated_data.get("description"),
            location=self.validated_data.get("location"),
        )


class UpdateTimelineBlockSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=200, required=False)
    start_time = serializers.DateTimeField(required=False)
    end_time = serializers.DateTimeField(required=False)
    description = serializers.CharField(
        required=False, allow_blank=True, allow_null=True
    )
    location = serializers.CharField(
        max_length=300, required=False, allow_blank=True, allow_null=True
    )
    order = serializers.IntegerField(min_value=0, required=False)

    PROTECTED_FIELDS = PROTECTED_FIELDS

    def validate(self, attrs):
        _reject_protected_fields(attrs, self.initial_data, self.PROTECTED_FIELDS)
        return attrs
