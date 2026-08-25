import datetime
from datetime import timedelta

from django.db import transaction


def _safe_subtract_days(d: datetime.date, days: int) -> datetime.date:
    """Subtract days from a date, clamping to date.min on overflow."""
    try:
        return d - timedelta(days=days)
    except OverflowError:
        return datetime.date.min
from django.db.models import Prefetch

from .models import (
    Event,
    EventActivityLog,
    EventBudgetItem,
    EventQuestionAnswer,
    EventStage,
    EventStageTemplate,
    EventTask,
    EventTemplate,
    EventVendorRequirement,
)
from .template_seeders.rwanda_wedding import (
    RWANDA_WEDDING_TEMPLATE_SLUG,
    ensure_rwanda_wedding_template,
)
from .workspace_template_registry import registry

# ------------------------------------------------------------------
# Registry bootstrap — register built-in template generators here.
# ------------------------------------------------------------------


def _resolve_wedding_rwanda(event: Event) -> EventTemplate | None:
    """Return the Rwanda wedding template, creating it if necessary."""
    # Fast path: look up by stable slug first.
    template = EventTemplate.objects.filter(
        slug=RWANDA_WEDDING_TEMPLATE_SLUG, is_active=True
    ).first()
    if template:
        return template
    # Slow path: seed the template from scratch.
    return ensure_rwanda_wedding_template()


registry.register(
    "wedding",
    "Rwanda",
    _resolve_wedding_rwanda,
)


# ------------------------------------------------------------------
# Workspace generation
# ------------------------------------------------------------------


def _resolve_template(event: Event) -> EventTemplate | None:
    """Return the ``EventTemplate`` to use for *event*.

    1. If a specialised generator is registered for ``(event_type, country)``
       in the :data:`registry`, call it and return the result.
    2. Otherwise fall back to the generic DB lookup.
    """
    generator = registry.get(event.event_type, event.country)
    if generator is not None:
        return generator(event)

    return (
        EventTemplate.objects.filter(
            event_type=event.event_type,
            country__iexact=event.country,
            is_active=True,
        )
        .prefetch_related(
            Prefetch(
                "stages",
                queryset=EventStageTemplate.objects.prefetch_related(
                    "tasks", "budget_items", "vendor_requirements", "questions"
                ).order_by("order"),
            )
        )
        .order_by("-version", "-updated_at")
        .first()
    )


@transaction.atomic
def generate_event_workspace(event: Event) -> list[EventStage]:
    existing = list(event.workspace_stages.order_by("order"))
    if existing:
        return existing

    template = _resolve_template(event)
    if not template:
        return []

    generated_stages = _materialize_template(event, template)

    # Record which template version was used.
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
    return generated_stages


def _materialize_template(event: Event, template: EventTemplate) -> list[EventStage]:
    """Create EventStage / Task / Budget / Vendor / Question records from a template."""
    generated_stages = []
    for stage_template in template.stages.all():
        stage = EventStage.objects.create(
            event=event,
            template_stage=stage_template,
            name=stage_template.name,
            slug=stage_template.slug,
            description=stage_template.description,
            order=stage_template.order,
        )
        generated_stages.append(stage)

        EventTask.objects.bulk_create(
            [
                EventTask(
                    event=event,
                    stage=stage,
                    title=item.title,
                    description=item.description,
                    due_date=(
                        _safe_subtract_days(event.event_date, item.days_before_event)
                        if item.days_before_event is not None
                        else None
                    ),
                    order=item.order,
                )
                for item in stage_template.tasks.all()
            ]
        )
        EventBudgetItem.objects.bulk_create(
            [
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
            ]
        )
        EventVendorRequirement.objects.bulk_create(
            [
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
            ]
        )
        EventQuestionAnswer.objects.bulk_create(
            [
                EventQuestionAnswer(
                    event=event,
                    stage=stage,
                    question_template=item,
                    question=item.prompt,
                )
                for item in stage_template.questions.all()
            ]
        )

    return generated_stages


# ------------------------------------------------------------------
# Workspace migration / upgrade
# ------------------------------------------------------------------


def check_workspace_upgrade(event: Event) -> dict:
    """Check whether a template upgrade is available for *event*.

    Returns a dict with:
      - ``upgrade_available``: bool
      - ``current_version``: int  (the version the workspace was built from)
      - ``latest_version``: int   (the latest active template version)
      - ``template_name``: str
      - ``changes``: list of human-readable change descriptions
    """
    template = _resolve_template(event)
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
        # Diff: count new stages, tasks, budget items, vendor requirements.
        existing_stage_slugs = set(
            event.workspace_stages.values_list("slug", flat=True)
        )
        new_stage_slugs = (
            set(template.stages.values_list("slug", flat=True)) - existing_stage_slugs
        )
        if new_stage_slugs:
            changes.append(
                f"{len(new_stage_slugs)} new stage(s): {', '.join(sorted(new_stage_slugs))}"
            )

        # Check for new tasks in existing stages.
        for stage in event.workspace_stages.select_related("template_stage").all():
            if not stage.template_stage:
                continue
            existing_titles = set(stage.tasks.values_list("title", flat=True))
            new_tasks = stage.template_stage.tasks.exclude(title__in=existing_titles)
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


@transaction.atomic
def migrate_event_workspace(event: Event) -> dict:
    """Migrate an event workspace to the latest template version.

    Strategy:
      1. For each stage in the latest template that doesn't exist yet in the
         workspace, create the stage and all its child items.
      2. For existing stages, add any new tasks / budget items / vendor
         requirements / questions that don't already exist (matched by title).
      3. Preserve all user progress (status, notes, actual_cost, etc.).
      4. Update ``event.template_version`` to the latest version.

    Returns a summary dict.
    """
    template = _resolve_template(event)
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
            # Brand-new stage — create it and all children.
            stage = EventStage.objects.create(
                event=event,
                template_stage=stage_template,
                name=stage_template.name,
                slug=stage_template.slug,
                description=stage_template.description,
                order=stage_template.order,
            )
            EventTask.objects.bulk_create(
                [
                    EventTask(
                        event=event,
                        stage=stage,
                        title=t.title,
                        description=t.description,
                        due_date=(
                            event.event_date - timedelta(days=t.days_before_event)
                        )
                        if t.days_before_event is not None
                        else None,
                        order=t.order,
                    )
                    for t in stage_template.tasks.all()
                ]
            )
            EventBudgetItem.objects.bulk_create(
                [
                    EventBudgetItem(
                        event=event,
                        stage=stage,
                        category=b.category,
                        item=b.item,
                        estimated_cost=b.estimated_cost,
                        notes=b.notes,
                        order=b.order,
                    )
                    for b in stage_template.budget_items.all()
                ]
            )
            EventVendorRequirement.objects.bulk_create(
                [
                    EventVendorRequirement(
                        event=event,
                        stage=stage,
                        category=v.category,
                        title=v.title,
                        description=v.description,
                        minimum_budget=v.minimum_budget,
                        maximum_budget=v.maximum_budget,
                        order=v.order,
                    )
                    for v in stage_template.vendor_requirements.all()
                ]
            )
            EventQuestionAnswer.objects.bulk_create(
                [
                    EventQuestionAnswer(
                        event=event,
                        stage=stage,
                        question_template=q,
                        question=q.prompt,
                    )
                    for q in stage_template.questions.all()
                ]
            )
            summary["stages_added"] += 1
            summary["tasks_added"] += stage_template.tasks.count()
            summary["budget_items_added"] += stage_template.budget_items.count()
            summary["vendor_requirements_added"] += (
                stage_template.vendor_requirements.count()
            )
            summary["questions_added"] += stage_template.questions.count()
        else:
            # Existing stage — merge new items.
            existing_stage.template_stage = stage_template
            existing_stage.name = stage_template.name
            existing_stage.description = stage_template.description
            existing_stage.save(
                update_fields=["template_stage", "name", "description", "updated_at"]
            )

            existing_task_titles = set(
                existing_stage.tasks.values_list("title", flat=True)
            )
            new_tasks = stage_template.tasks.exclude(title__in=existing_task_titles)
            if new_tasks.exists():
                EventTask.objects.bulk_create(
                    [
                        EventTask(
                            event=event,
                            stage=existing_stage,
                            title=t.title,
                            description=t.description,
                            due_date=(
                                event.event_date - timedelta(days=t.days_before_event)
                            )
                            if t.days_before_event is not None
                            else None,
                            order=t.order,
                        )
                        for t in new_tasks
                    ]
                )
                summary["tasks_added"] += new_tasks.count()

            existing_budget_items = set(
                existing_stage.budget_items.values_list("item", flat=True)
            )
            new_budget = stage_template.budget_items.exclude(
                item__in=existing_budget_items
            )
            if new_budget.exists():
                EventBudgetItem.objects.bulk_create(
                    [
                        EventBudgetItem(
                            event=event,
                            stage=existing_stage,
                            category=b.category,
                            item=b.item,
                            estimated_cost=b.estimated_cost,
                            notes=b.notes,
                            order=b.order,
                        )
                        for b in new_budget
                    ]
                )
                summary["budget_items_added"] += new_budget.count()

            existing_vendor_titles = set(
                existing_stage.vendor_requirements.values_list("title", flat=True)
            )
            new_vendor = stage_template.vendor_requirements.exclude(
                title__in=existing_vendor_titles
            )
            if new_vendor.exists():
                EventVendorRequirement.objects.bulk_create(
                    [
                        EventVendorRequirement(
                            event=event,
                            stage=existing_stage,
                            category=v.category,
                            title=v.title,
                            description=v.description,
                            minimum_budget=v.minimum_budget,
                            maximum_budget=v.maximum_budget,
                            order=v.order,
                        )
                        for v in new_vendor
                    ]
                )
                summary["vendor_requirements_added"] += new_vendor.count()

            existing_questions = set(
                existing_stage.questions.values_list("question", flat=True)
            )
            new_questions = stage_template.questions.exclude(
                prompt__in=existing_questions
            )
            if new_questions.exists():
                EventQuestionAnswer.objects.bulk_create(
                    [
                        EventQuestionAnswer(
                            event=event,
                            stage=existing_stage,
                            question_template=q,
                            question=q.prompt,
                        )
                        for q in new_questions
                    ]
                )
                summary["questions_added"] += new_questions.count()

    # Update the event's template version.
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


def log_workspace_activity(event, actor, action, instance, details=None):
    # Support both Django ORM models (have _meta) and domain entities (plain dataclasses).
    entity_type = getattr(getattr(instance, "_meta", None), "model_name", None)
    if entity_type is None:
        entity_type = type(instance).__name__.lower()
    return EventActivityLog.objects.create(
        event=event,
        actor=actor,
        actor_email=getattr(actor, "email", None),
        action=action,
        entity_type=entity_type,
        entity_id=instance.id,
        details=details or {},
    )
