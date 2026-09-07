"""Event and EventType API input serializers.

Maps API requests to Application commands.  Does NOT own business rules.
"""

from decimal import Decimal

from django.conf import settings as django_settings
from rest_framework import serializers

from application.events.event.commands import (
    CreateEventCommand,
    UpdateEventCommand,
)
from interface.events.models import EventTypeConfig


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
