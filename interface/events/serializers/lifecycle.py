"""Event lifecycle transition and clone serializers.

Thin command mappers — do NOT implement state transitions here.
Domain/Application remain authoritative for lifecycle rules.
"""

from rest_framework import serializers

from application.events.event.commands import (
    ArchiveEventCommand,
    CancelEventCommand,
    CloneEventCommand,
    CompleteEventCommand,
    DeleteEventCommand,
    RestoreEventCommand,
)
from interface.events.models import Event


class CompleteEventSerializer(serializers.Serializer):
    def to_command(self, event_id, actor_id):
        return CompleteEventCommand(event_id=event_id, actor_id=actor_id)


class CancelEventSerializer(serializers.Serializer):
    def to_command(self, event_id, actor_id):
        return CancelEventCommand(event_id=event_id, actor_id=actor_id)


class ArchiveEventSerializer(serializers.Serializer):
    def to_command(self, event_id, actor_id):
        return ArchiveEventCommand(event_id=event_id, actor_id=actor_id)


class RestoreEventSerializer(serializers.Serializer):
    def to_command(self, event_id, actor_id):
        return RestoreEventCommand(event_id=event_id, actor_id=actor_id)


class DeleteEventSerializer(serializers.Serializer):
    def to_command(self, event_id, actor_id):
        return DeleteEventCommand(event_id=event_id, actor_id=actor_id)


class CloneEventSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=200, required=False, allow_blank=True)
    event_date = serializers.DateField(required=False)

    def to_command(self, event_id, actor_id):
        return CloneEventCommand(
            event_id=event_id,
            actor_id=actor_id,
            name=self.validated_data.get("name") or None,
            event_date=self.validated_data.get("event_date"),
        )


class TransitionEventStatusSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=Event.Status.choices)

    def to_command(self, event_id, actor_id):
        from application.events.event.commands import TransitionEventStatusCommand

        return TransitionEventStatusCommand(
            event_id=event_id,
            actor_id=actor_id,
            target_status=self.validated_data["status"],
        )
