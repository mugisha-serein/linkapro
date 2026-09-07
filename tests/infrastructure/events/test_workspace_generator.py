"""Tests for the infrastructure workspace generator.

Verifies that DjangoWorkspaceGenerator:
  - Creates workspace records from templates
  - No-ops when no template exists
  - No-ops when workspace already exists
  - Uses infrastructure.events.models (NOT interface.events.models)
"""

from __future__ import annotations

import uuid

from django.test import TestCase, TransactionTestCase

from infrastructure.events.workspace_generator import DjangoWorkspaceGenerator
from interface.events.models import (
    Event,
    EventActivityLog,
    EventBudgetItem,
    EventQuestionAnswer,
    EventStage,
    EventTemplate,
    EventTask,
    EventVendorRequirement,
)
from tests.factories import create_event, create_user


def _make_template():
    """Create an EventTemplate with stages, tasks, budget items, etc."""
    template = EventTemplate.objects.create(
        slug="test-workspace-template",
        name="Test Workspace Template",
        event_type="wedding",
        country="Rwanda",
        description="Test template",
        version=1,
        is_active=True,
    )
    from interface.events.models import (
        EventBudgetItemTemplate,
        EventQuestionTemplate,
        EventStageTemplate,
        EventTaskTemplate,
        EventVendorRequirementTemplate,
    )

    stage = EventStageTemplate.objects.create(
        template=template,
        name="Planning",
        slug="planning",
        description="Plan the event",
        order=1,
    )

    EventTaskTemplate.objects.create(
        stage=stage,
        title="Book venue",
        description="Find and book a venue",
        days_before_event=30,
        order=1,
    )

    EventBudgetItemTemplate.objects.create(
        stage=stage,
        category="venue",
        item="Venue rental",
        estimated_cost=100000,
        notes="Main venue cost",
        order=1,
    )

    EventVendorRequirementTemplate.objects.create(
        stage=stage,
        category="venue",
        title="Find venue vendor",
        description="Select a venue",
        maximum_budget=150000,
        order=1,
    )

    EventQuestionTemplate.objects.create(
        stage=stage,
        prompt="Is the venue confirmed?",
        order=1,
    )

    return template


class TestDjangoWorkspaceGenerator(TestCase):
    """Test the workspace generator port implementation."""

    def setUp(self):
        self.generator = DjangoWorkspaceGenerator()
        self.owner = create_user()

    def test_generates_workspace_from_template(self):
        template = _make_template()
        event = create_event(planner=self.owner, event_type="wedding", country="Rwanda")

        self.generator.generate_for_event(event.id)

        stages = EventStage.objects.filter(event_id=event.id)
        self.assertEqual(stages.count(), 1)
        self.assertEqual(stages.first().name, "Planning")

        tasks = EventTask.objects.filter(event_id=event.id)
        self.assertEqual(tasks.count(), 1)
        self.assertEqual(tasks.first().title, "Book venue")

        budget_items = EventBudgetItem.objects.filter(event_id=event.id)
        self.assertEqual(budget_items.count(), 1)

        vendor_reqs = EventVendorRequirement.objects.filter(event_id=event.id)
        self.assertEqual(vendor_reqs.count(), 1)

        questions = EventQuestionAnswer.objects.filter(event_id=event.id)
        self.assertEqual(questions.count(), 1)

    def test_noop_when_no_template_exists(self):
        event = create_event(planner=self.owner, event_type="corporate", country="US")

        self.generator.generate_for_event(event.id)

        stages = EventStage.objects.filter(event_id=event.id)
        self.assertEqual(stages.count(), 0)

    def test_noop_when_workspace_already_exists(self):
        template = _make_template()
        event = create_event(planner=self.owner, event_type="wedding", country="Rwanda")

        # Generate once
        self.generator.generate_for_event(event.id)
        first_count = EventStage.objects.filter(event_id=event.id).count()

        # Generate again — should not duplicate
        self.generator.generate_for_event(event.id)
        second_count = EventStage.objects.filter(event_id=event.id).count()
        self.assertEqual(first_count, second_count)

    def test_handles_nonexistent_event(self):
        # Should not raise
        self.generator.generate_for_event(uuid.uuid4())

    def test_records_activity_log(self):
        template = _make_template()
        event = create_event(planner=self.owner, event_type="wedding", country="Rwanda")

        self.generator.generate_for_event(event.id)

        logs = EventActivityLog.objects.filter(
            event_id=event.id, action="workspace_generated"
        )
        self.assertEqual(logs.count(), 1)
        self.assertEqual(logs.first().actor_id, self.owner.id)

    def test_uses_infrastructure_models_not_interface(self):
        """Verify the generator imports from infrastructure.events.models."""
        import inspect
        source = inspect.getsource(DjangoWorkspaceGenerator.generate_for_event)
        self.assertIn("infrastructure.events.models", source)
        self.assertNotIn("interface.events.models", source)


class TestWorkspaceGeneratorArchitecture(TransactionTestCase):
    """Verify workspace generator has no Interface imports."""

    def test_no_interface_imports(self):
        from infrastructure.events.workspace_generator import DjangoWorkspaceGenerator
        import ast
        import inspect
        source = inspect.getsource(DjangoWorkspaceGenerator)
        tree = ast.parse(source)
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                if isinstance(node, ast.ImportFrom) and node.module:
                    module = node.module
                elif isinstance(node, ast.Import):
                    for alias in node.names:
                        module = alias.name
                else:
                    continue
                if module and module.startswith("interface."):
                    self.fail(f"Workspace generator imports from interface: {module}")
