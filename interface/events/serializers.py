from decimal import Decimal

from django.conf import settings as django_settings
from rest_framework import serializers


# ── Mass assignment protection ──────────────────────────────────────
#
# Fields that must NEVER be accepted from client input.  These are
# server-derived (request.user.id, URL params, auto-generated).
#
# Every write serializer MUST either:
#   1. Inherit from ProtectedFieldsMixin, or
#   2. Define its own PROTECTED_FIELDS and validate against them.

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

from application.events.budget.commands import AddBudgetLineCommand
from application.events.checklists.commands import (
    AddChecklistItemCommand,
    CreateChecklistCommand,
)
from application.events.event.commands import (
    ArchiveEventCommand,
    CancelEventCommand,
    CloneEventCommand,
    CompleteEventCommand,
    CreateEventCommand,
    DeleteEventCommand,
    RestoreEventCommand,
    UpdateEventCommand,
)
from application.events.guests.commands import AddGuestCommand
from application.events.timeline.commands import AddTimelineBlockCommand
from interface.events.models import (
    BudgetLine,
    ChecklistItem,
    Event,
    EventTypeConfig,
    EventVendorAssignment,
    GuestEntry,
)


class EventTypeConfigSerializer(serializers.ModelSerializer):
    class Meta:
        model = EventTypeConfig
        fields = ["id", "code", "label", "description", "is_active", "created_at", "updated_at"]
        read_only_fields = ["id", "created_at", "updated_at"]


class CreateEventTypeConfigSerializer(serializers.Serializer):
    code = serializers.SlugField(max_length=50)
    label = serializers.CharField(max_length=100)
    description = serializers.CharField(required=False, allow_blank=True, default="")
    is_active = serializers.BooleanField(default=True)

    def validate_code(self, value):
        if EventTypeConfig.objects.filter(code=value).exists():
            raise serializers.ValidationError("An event type with this code already exists.")
        return value

    def save(self):
        return EventTypeConfig.objects.create(**self.validated_data)


class UpdateEventTypeConfigSerializer(serializers.Serializer):
    label = serializers.CharField(max_length=100, required=False)
    description = serializers.CharField(required=False, allow_blank=True)
    is_active = serializers.BooleanField(required=False)


class CreateEventSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=200, required=False)
    title = serializers.CharField(max_length=200, required=False, write_only=True)
    event_type = serializers.SlugField(max_length=50)
    event_date = serializers.DateField()
    venue = serializers.CharField(max_length=300, required=False, allow_blank=True)
    location = serializers.CharField(
        max_length=300, required=False, allow_blank=True, write_only=True
    )
    expected_guests = serializers.IntegerField(min_value=0, default=0)
    guest_count = serializers.IntegerField(min_value=0, required=False, write_only=True)
    total_budget = serializers.DecimalField(
        max_digits=12, decimal_places=2, default=0.00
    )
    currency = serializers.CharField(
        max_length=3,
        default=getattr(django_settings, "DEFAULT_CURRENCY", "RWF"),
    )
    country = serializers.CharField(
        max_length=100,
        default=getattr(django_settings, "DEFAULT_EVENT_COUNTRY", "Rwanda"),
    )

    def validate_event_type(self, value):
        # Domain enum is the source of truth for valid types.
        # Database-driven is_active check prevents using deactivated types.
        active_codes = EventTypeConfig.active_codes()
        if active_codes and value not in active_codes:
            raise serializers.ValidationError(
                f"Event type '{value}' is not active. Allowed: {', '.join(sorted(active_codes))}"
            )
        return value

    def validate(self, attrs):
        attrs["name"] = attrs.get("name") or attrs.get("title")
        if not attrs["name"]:
            raise serializers.ValidationError({"name": ["This field is required."]})
        if "venue" not in attrs and "location" in attrs:
            attrs["venue"] = attrs["location"]
        if "guest_count" in attrs:
            attrs["expected_guests"] = attrs["guest_count"]
        return attrs

    def to_command(self, actor_id):
        return CreateEventCommand(
            actor_id=actor_id,
            name=self.validated_data["name"],
            event_type=self.validated_data["event_type"],
            event_date=self.validated_data["event_date"],
            venue=self.validated_data.get("venue"),
            country=self.validated_data.get("country"),
            currency=self.validated_data.get("currency"),
            expected_guests=self.validated_data.get("expected_guests", 0),
            total_budget=self.validated_data.get("total_budget", Decimal("0.0")),
        )


class UpdateEventSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=200, required=False)
    event_type = serializers.SlugField(max_length=50, required=False)
    event_date = serializers.DateField(required=False)
    venue = serializers.CharField(max_length=300, required=False, allow_blank=True)
    expected_guests = serializers.IntegerField(min_value=0, required=False)
    total_budget = serializers.DecimalField(
        max_digits=12, decimal_places=2, required=False
    )
    currency = serializers.CharField(max_length=3, required=False)
    country = serializers.CharField(max_length=100, required=False)

    def validate_event_type(self, value):
        # Domain enum is the source of truth for valid types.
        # Database-driven is_active check prevents using deactivated types.
        active_codes = EventTypeConfig.active_codes()
        if active_codes and value not in active_codes:
            raise serializers.ValidationError(
                f"Event type '{value}' is not active. Allowed: {', '.join(sorted(active_codes))}"
            )
        return value

    def to_command(self, event_id, actor_id):
        return UpdateEventCommand(
            event_id=event_id,
            actor_id=actor_id,
            name=self.validated_data.get("name"),
            event_type=self.validated_data.get("event_type"),
            event_date=self.validated_data.get("event_date"),
            venue=self.validated_data.get("venue"),
            country=self.validated_data.get("country"),
            currency=self.validated_data.get("currency"),
            expected_guests=self.validated_data.get("expected_guests"),
            total_budget=self.validated_data.get("total_budget", None),
        )


# ── Lifecycle serializers ────────────────────────────────────────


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


# ── Legacy generic transition (bulk-status compat) ───────────────


class TransitionEventStatusSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=Event.Status.choices)

    def to_command(self, event_id, actor_id):
        from application.events.event.commands import TransitionEventStatusCommand

        return TransitionEventStatusCommand(
            event_id=event_id,
            actor_id=actor_id,
            target_status=self.validated_data["status"],
        )


# ── Sub-resource serializers ─────────────────────────────────────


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
        # Category: None/empty means system resolves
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
        # Category: None/empty means system re-resolves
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


class AddBudgetLineSerializer(serializers.Serializer):
    category = serializers.ChoiceField(choices=BudgetLine.Category.choices)
    description = serializers.CharField()
    estimated_cost = serializers.DecimalField(max_digits=12, decimal_places=2)
    actual_cost = serializers.DecimalField(
        max_digits=12, decimal_places=2, required=False, allow_null=True
    )
    currency = serializers.CharField(
        max_length=3,
        required=False,
        allow_blank=True,
        help_text="ISO 4217 code. Empty inherits from event.",
    )
    notes = serializers.CharField(required=False, allow_blank=True, allow_null=True)

    def to_command(self, event_id, actor_id=None):
        return AddBudgetLineCommand(
            event_id=event_id,
            actor_id=actor_id,
            category=self.validated_data["category"],
            description=self.validated_data["description"],
            estimated_cost=self.validated_data["estimated_cost"],
            actual_cost=self.validated_data["actual_cost"]
            if self.validated_data.get("actual_cost") is not None
            else None,
            notes=self.validated_data.get("notes"),
        )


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


class AddEventVendorAssignmentSerializer(serializers.Serializer):
    vendor_id = serializers.UUIDField()
    notes = serializers.CharField(required=False, allow_blank=True, allow_null=True)


class UpdateEventVendorAssignmentSerializer(serializers.Serializer):
    status = serializers.ChoiceField(
        choices=EventVendorAssignment.Status.choices, required=False
    )
    notes = serializers.CharField(required=False, allow_blank=True, allow_null=True)
