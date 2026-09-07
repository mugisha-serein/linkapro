"""Workspace generator — orchestration of workspace creation.

This module owns the DjangoWorkspaceGenerator class which implements
the WorkspaceGenerationPort.  It coordinates:
1. Event loading
2. Template resolution
3. Materialization (via shared materializer)
4. Activity logging

The generator does NOT own:
- Template registry (template_registry.py)
- Template resolution (template_resolver.py)
- Materialization logic (materializer.py)
- Migration logic (migration.py)
"""
from __future__ import annotations

import logging
import uuid

logger = logging.getLogger(__name__)


class DjangoWorkspaceGenerator:
    """Generate workspace stages/tasks/budget from templates.

    Implements ``application.events.shared.ports.WorkspaceGenerationPort``.
    Uses ``infrastructure.events.models`` — never ``interface.events.models``.
    """

    def generate_for_event(self, event_id: uuid.UUID) -> None:
        from infrastructure.events.models import (
            Event as DjangoEvent,
            EventActivityLog,
            EventBudgetItem,
            EventQuestionAnswer,
            EventStage,
            EventStageTemplate,
            EventTask,
            EventTemplate,
            EventVendorRequirement,
        )
        from .materializer import materialize_template
        from .template_resolver import load_event, resolve_template

        event = load_event(event_id)
        if event is None:
            logger.warning(
                "workspace_generator_event_not_found",
                extra={"event_id": str(event_id)},
            )
            return

        existing = list(event.workspace_stages.order_by("order"))
        if existing:
            return

        template = resolve_template(event, EventTemplate, EventStageTemplate)
        if not template:
            return

        materialize_template(
            event,
            template,
            EventStage,
            EventTask,
            EventBudgetItem,
            EventVendorRequirement,
            EventQuestionAnswer,
            EventStageTemplate,
        )

        event.template_version = template.version
        event.save(update_fields=["template_version", "updated_at"])

        EventActivityLog.objects.create(
            event=event,
            actor=event.planner,
            actor_email=event.planner.email if event.planner else None,
            action="workspace_generated",
            entity_type="event",
            entity_id=event.id,
            details={"template": template.slug, "template_version": template.version},
        )

    def check_upgrade(self, event_id: uuid.UUID) -> dict:
        """Check whether a template upgrade is available for *event_id*."""
        from infrastructure.events.models import (
            Event as DjangoEvent,
            EventStageTemplate,
            EventTemplate,
        )
        from .template_resolver import load_event, resolve_template

        event = load_event(event_id)
        if event is None:
            return {
                "upgrade_available": False,
                "current_version": 0,
                "latest_version": 0,
                "template_name": "",
                "changes": [],
            }

        template = resolve_template(event, EventTemplate, EventStageTemplate)
        if not template:
            return {
                "upgrade_available": False,
                "current_version": event.template_version,
                "latest_version": event.template_version,
                "template_name": "",
                "changes": [],
            }

        current = event.template_version
        latest = template.version

        changes = []
        if latest > current:
            existing_stage_slugs = set(
                event.workspace_stages.values_list("slug", flat=True)
            )
            new_stage_slugs = (
                set(template.stages.values_list("slug", flat=True))
                - existing_stage_slugs
            )
            if new_stage_slugs:
                changes.append(
                    f"{len(new_stage_slugs)} new stage(s): "
                    f"{', '.join(sorted(new_stage_slugs))}"
                )

            for stage in event.workspace_stages.select_related(
                "template_stage"
            ).all():
                if not stage.template_stage:
                    continue
                existing_titles = set(
                    stage.tasks.values_list("title", flat=True)
                )
                new_tasks = stage.template_stage.tasks.exclude(
                    title__in=existing_titles
                )
                if new_tasks.exists():
                    changes.append(
                        f"{new_tasks.count()} new task(s) in stage '{stage.name}'"
                    )

        return {
            "upgrade_available": len(changes) > 0,
            "current_version": current,
            "latest_version": latest,
            "template_name": template.name,
            "changes": changes,
        }

    def migrate_to_latest(self, event_id: uuid.UUID) -> dict:
        """Migrate an event workspace to the latest template version."""
        from .migration import migrate_to_latest as _migrate

        return _migrate(event_id)
