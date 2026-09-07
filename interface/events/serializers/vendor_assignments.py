"""Vendor assignment API input serializers.

Preserves: vendor ID handling, status choices, authorization boundaries.
Business rules belong to Application/Domain.
"""

from rest_framework import serializers

from interface.events.models import EventVendorAssignment


class AddEventVendorAssignmentSerializer(serializers.Serializer):
    vendor_id = serializers.UUIDField()
    notes = serializers.CharField(required=False, allow_blank=True, allow_null=True)


class UpdateEventVendorAssignmentSerializer(serializers.Serializer):
    status = serializers.ChoiceField(
        choices=EventVendorAssignment.Status.choices, required=False
    )
    notes = serializers.CharField(required=False, allow_blank=True, allow_null=True)
