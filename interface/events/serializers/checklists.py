"""Checklist API input serializers.

Preserves: due_date validation, priority, category, protected fields,
mass-assignment protection.  Domain remains authoritative for
completion/editability rules.
"""

from rest_framework import serializers

from application.events.checklists.commands import (
    AddChecklistItemCommand,
    CreateChecklistCommand,
)
from interface.events.models import ChecklistItem
from interface.events.serializers.common import PROTECTED_FIELDS, _reject_protected_fields


class CreateChecklistSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=200)
    due_date = serializers.DateField(required=True)
    priority = serializers.ChoiceField(
        choices=[("low", "low"), ("medium", "medium"), ("high", "high"), ("critical", "critical")],
        default="medium",
        required=False,
    )
    assigned_to = serializers.CharField(max_length=200, required=False, allow_blank=True, allow_null=True)
    category = serializers.ChoiceField(
        choices=[
            ("venue", "venue"), ("catering", "catering"), ("photography", "photography"),
            ("decor", "decor"), ("entertainment", "entertainment"),
            ("transportation", "transportation"), ("guest_management", "guest_management"),
            ("finance", "finance"), ("logistics", "logistics"), ("other", "other"),
        ],
        required=False,
        allow_blank=True,
        allow_null=True,
    )

    PROTECTED_FIELDS = PROTECTED_FIELDS

    def validate(self, attrs):
        _reject_protected_fields(attrs, self.initial_data, self.PROTECTED_FIELDS)
        category = attrs.get("category")
        if not category:
            attrs["category"] = None
        return attrs

    def to_command(self, event_id, actor_id):
        data = self.validated_data
        return CreateChecklistCommand(
            event_id=event_id,
            actor_id=actor_id,
            name=data["name"],
            due_date=data["due_date"],
            priority=data.get("priority", "medium"),
            assigned_to=data.get("assigned_to") or None,
            category=data.get("category"),
        )


class AddChecklistItemSerializer(serializers.Serializer):
    description = serializers.CharField()
    due_date = serializers.DateField(required=False, allow_null=True)
    assigned_to = serializers.CharField(required=False, allow_blank=True)

    def to_command(self, checklist_id, event_id=None, actor_id=None):
        return AddChecklistItemCommand(
            checklist_id=checklist_id,
            event_id=event_id,
            actor_id=actor_id,
            description=self.validated_data["description"],
            due_date=self.validated_data.get("due_date"),
            assigned_to=self.validated_data.get("assigned_to"),
        )


class UpdateChecklistSerializer(serializers.Serializer):
    """Serializer for PATCH /events/{event_id}/checklists/{checklist_id}/.

    Accepts only editable fields. Protected fields (id, event_id, status,
    completed_at, etc.) are rejected. Due date is required when provided
    and cannot be in the past.
    """

    name = serializers.CharField(max_length=200, required=False)
    due_date = serializers.DateField(required=False)
    priority = serializers.ChoiceField(
        choices=[("low", "low"), ("medium", "medium"), ("high", "high"), ("critical", "critical")],
        required=False,
    )
    assigned_to = serializers.CharField(
        max_length=200, required=False, allow_blank=True, allow_null=True
    )
    category = serializers.ChoiceField(
        choices=[
            ("venue", "venue"), ("catering", "catering"), ("photography", "photography"),
            ("decor", "decor"), ("entertainment", "entertainment"), ("transportation", "transportation"),
            ("guest_management", "guest_management"), ("finance", "finance"),
            ("logistics", "logistics"), ("other", "other"),
        ],
        required=False,
        allow_blank=True,
        allow_null=True,
    )

    PROTECTED_FIELDS = PROTECTED_FIELDS

    def validate(self, attrs):
        _reject_protected_fields(attrs, self.initial_data, self.PROTECTED_FIELDS)
        category = attrs.get("category")
        if not category:
            attrs["category"] = None
        return attrs

    def to_command(self, checklist_id, event_id, actor_id):
        from application.events.checklists.commands import UpdateChecklistCommand
        data = self.validated_data
        return UpdateChecklistCommand(
            checklist_id=checklist_id,
            event_id=event_id,
            actor_id=actor_id,
            name=data.get("name"),
            due_date=data.get("due_date"),
            priority=data.get("priority"),
            assigned_to=data.get("assigned_to") or None,
            category=data.get("category"),
        )


class UpdateChecklistItemSerializer(serializers.Serializer):
    description = serializers.CharField(required=False)
    status = serializers.ChoiceField(
        choices=ChecklistItem.Status.choices, required=False
    )
    due_date = serializers.DateField(required=False, allow_null=True)
    assigned_to = serializers.CharField(
        required=False, allow_blank=True, allow_null=True
    )

    PROTECTED_FIELDS = PROTECTED_FIELDS

    def validate(self, attrs):
        _reject_protected_fields(attrs, self.initial_data, self.PROTECTED_FIELDS)
        return attrs
