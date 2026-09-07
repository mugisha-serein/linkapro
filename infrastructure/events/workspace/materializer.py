"""Workspace materialization — create/update workspace records from templates.

This module owns the database-level creation of workspace entities
(Stage, Task, Budget Item, Vendor Requirement, Q&A) from template
definitions.  Both initial generation and migration use the shared
``materialize_stage_from_template`` function here.
"""
from __future__ import annotations

import datetime
import logging
from datetime import timedelta

logger = logging.getLogger(__name__)


def safe_subtract_days(d, days: int):
    """Subtract days from a date, clamping to date.min on overflow."""
    try:
        return d - timedelta(days=days)
    except OverflowError:
        return datetime.date.min


def materialize_stage_from_template(event, stage_template, EventStage, EventTask,
                                    EventBudgetItem, EventVendorRequirement,
                                    EventQuestionAnswer):
    """Create a single stage and all its child items from a stage template.

    Returns the created EventStage instance.
    """
    stage = EventStage.objects.create(
        event=event,
        template_stage=stage_template,
        name=stage_template.name,
        slug=stage_template.slug,
        description=stage_template.description,
        order=stage_template.order,
    )

    EventTask.objects.bulk_create([
        EventTask(
            event=event,
            stage=stage,
            title=item.title,
            description=item.description,
            due_date=(
                safe_subtract_days(event.event_date, item.days_before_event)
                if item.days_before_event is not None
                else None
            ),
            order=item.order,
        )
        for item in stage_template.tasks.all()
    ])

    EventBudgetItem.objects.bulk_create([
        EventBudgetItem(
            event=event,
            stage=stage,
            category=item.category,
            item=item.item,
            estimated_cost=item.estimated_cost,
            notes=item.notes,
            order=item.order,
        )
        for item in stage_template.budget_items.all()
    ])

    EventVendorRequirement.objects.bulk_create([
        EventVendorRequirement(
            event=event,
            stage=stage,
            category=item.category,
            title=item.title,
            description=item.description,
            minimum_budget=item.minimum_budget,
            maximum_budget=item.maximum_budget,
            order=item.order,
        )
        for item in stage_template.vendor_requirements.all()
    ])

    EventQuestionAnswer.objects.bulk_create([
        EventQuestionAnswer(
            event=event,
            stage=stage,
            question_template=item,
            question=item.prompt,
        )
        for item in stage_template.questions.all()
    ])

    return stage


def materialize_template(event, template, EventStage, EventTask, EventBudgetItem,
                         EventVendorRequirement, EventQuestionAnswer,
                         EventStageTemplate) -> list:
    """Create all workspace records from a template.

    Returns a list of created EventStage instances.
    """
    generated_stages: list = []
    for stage_template in template.stages.all():
        stage = materialize_stage_from_template(
            event, stage_template, EventStage, EventTask,
            EventBudgetItem, EventVendorRequirement, EventQuestionAnswer,
        )
        generated_stages.append(stage)
    return generated_stages


def add_new_items_for_stage(event, stage, stage_template, EventTask, EventBudgetItem,
                            EventVendorRequirement, EventQuestionAnswer) -> dict:
    """Add only NEW items to an existing stage during migration.

    Existing items are identified by title/item/prompt and skipped.
    Returns a summary dict with counts of added items.
    """
    summary = {
        "tasks_added": 0,
        "budget_items_added": 0,
        "vendor_requirements_added": 0,
        "questions_added": 0,
    }

    # Tasks — deduplicate by title
    existing_task_titles = set(stage.tasks.values_list("title", flat=True))
    new_tasks = stage_template.tasks.exclude(title__in=existing_task_titles)
    if new_tasks.exists():
        EventTask.objects.bulk_create([
            EventTask(
                event=event, stage=stage, title=t.title,
                description=t.description,
                due_date=(event.event_date - timedelta(days=t.days_before_event))
                if t.days_before_event is not None else None,
                order=t.order,
            ) for t in new_tasks
        ])
        summary["tasks_added"] = new_tasks.count()

    # Budget items — deduplicate by item name
    existing_budget_items = set(stage.budget_items.values_list("item", flat=True))
    new_budget = stage_template.budget_items.exclude(item__in=existing_budget_items)
    if new_budget.exists():
        EventBudgetItem.objects.bulk_create([
            EventBudgetItem(
                event=event, stage=stage, category=b.category,
                item=b.item, estimated_cost=b.estimated_cost,
                notes=b.notes, order=b.order,
            ) for b in new_budget
        ])
        summary["budget_items_added"] = new_budget.count()

    # Vendor requirements — deduplicate by title
    existing_vendor_titles = set(
        stage.vendor_requirements.values_list("title", flat=True)
    )
    new_vendor = stage_template.vendor_requirements.exclude(
        title__in=existing_vendor_titles
    )
    if new_vendor.exists():
        EventVendorRequirement.objects.bulk_create([
            EventVendorRequirement(
                event=event, stage=stage, category=v.category,
                title=v.title, description=v.description,
                minimum_budget=v.minimum_budget,
                maximum_budget=v.maximum_budget,
                order=v.order,
            ) for v in new_vendor
        ])
        summary["vendor_requirements_added"] = new_vendor.count()

    # Questions — deduplicate by prompt
    existing_questions = set(stage.questions.values_list("question", flat=True))
    new_questions = stage_template.questions.exclude(prompt__in=existing_questions)
    if new_questions.exists():
        EventQuestionAnswer.objects.bulk_create([
            EventQuestionAnswer(
                event=event, stage=stage, question_template=q,
                question=q.prompt,
            ) for q in new_questions
        ])
        summary["questions_added"] = new_questions.count()

    return summary
