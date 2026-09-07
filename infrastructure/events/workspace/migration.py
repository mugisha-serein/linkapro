"""Workspace migration — upgrade workspace to latest template version.

This module owns the migration logic that adds new stages/items
from a newer template version while preserving existing data.
"""
from __future__ import annotations

import logging
import uuid

from .materializer import add_new_items_for_stage

logger = logging.getLogger(__name__)


def migrate_to_latest(event_id: uuid.UUID) -> dict:
    """Migrate an event workspace to the latest template version.

    For each stage in the template:
    - If the stage doesn't exist yet → create it with all items
    - If the stage exists → update metadata, add only new items

    Returns a summary dict with migration results.
    """
    from django.db import transaction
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
    from .template_resolver import load_event, resolve_template

    event = load_event(event_id)
    if event is None:
        return {"migrated": False, "reason": "Event not found"}

    template = resolve_template(event, EventTemplate, EventStageTemplate)
    if not template:
        return {"migrated": False, "reason": "No template found"}

    current_version = event.template_version
    if template.version <= current_version:
        return {"migrated": False, "reason": "Already up to date"}

    summary = {
        "stages_added": 0,
        "tasks_added": 0,
        "budget_items_added": 0,
        "vendor_requirements_added": 0,
        "questions_added": 0,
    }

    existing_stage_map = {s.slug: s for s in event.workspace_stages.all()}

    for stage_template in template.stages.all():
        existing_stage = existing_stage_map.get(stage_template.slug)

        if existing_stage is None:
            # New stage — create it with all child items
            from .materializer import materialize_stage_from_template

            materialize_stage_from_template(
                event, stage_template, EventStage, EventTask,
                EventBudgetItem, EventVendorRequirement, EventQuestionAnswer,
            )
            summary["stages_added"] += 1
            summary["tasks_added"] += stage_template.tasks.count()
            summary["budget_items_added"] += stage_template.budget_items.count()
            summary["vendor_requirements_added"] += (
                stage_template.vendor_requirements.count()
            )
            summary["questions_added"] += stage_template.questions.count()
        else:
            # Existing stage — update metadata, add only new items
            existing_stage.template_stage = stage_template
            existing_stage.name = stage_template.name
            existing_stage.description = stage_template.description
            existing_stage.save(
                update_fields=[
                    "template_stage", "name", "description", "updated_at",
                ]
            )

            item_summary = add_new_items_for_stage(
                event, existing_stage, stage_template,
                EventTask, EventBudgetItem, EventVendorRequirement,
                EventQuestionAnswer,
            )
            for key, value in item_summary.items():
                summary[key] += value

    event.template_version = template.version
    event.save(update_fields=["template_version", "updated_at"])

    EventActivityLog.objects.create(
        event=event,
        actor=event.planner,
        actor_email=event.planner.email if event.planner else None,
        action="workspace_migrated",
        entity_type="event",
        entity_id=event.id,
        details={
            "from_version": current_version,
            "to_version": template.version,
            "template": template.slug,
            **summary,
        },
    )

    summary["migrated"] = True
    summary["from_version"] = current_version
    summary["to_version"] = template.version
    return summary
