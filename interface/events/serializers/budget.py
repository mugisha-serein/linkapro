"""Budget line API input serializer.

Preserves: Decimal input handling, category choices, command mapping.
"""

from rest_framework import serializers

from application.events.budget.commands import AddBudgetLineCommand
from interface.events.models import BudgetLine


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
