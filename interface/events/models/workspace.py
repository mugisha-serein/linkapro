"""Workspace models — collaborative event-planning UI models and their templates.

These models live intentionally *outside* the DDD boundary.  They support
the collaborative event-planning workspace UI and carry interface-layer
concerns such as optimistic concurrency (``version`` fields) and
``select_for_update()`` locking.
"""

import uuid

from django.db import models
from django.utils import timezone

from interface.events.models.event import Event
from interface.events.models.validators import validate_secure_url

# ---------------------------------------------------------------------------
# Template models — used by the workspace generator to bootstrap new events
# ---------------------------------------------------------------------------


class EventTemplate(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    slug = models.SlugField(max_length=120, unique=True)
    name = models.CharField(max_length=200)
    event_type = models.CharField(max_length=20, choices=Event.EventType.choices)
    country = models.CharField(max_length=100)
    description = models.TextField(blank=True)
    version = models.PositiveIntegerField(default=1)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [models.Index(fields=["event_type", "country", "is_active"])]


class EventStageTemplate(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    template = models.ForeignKey(
        EventTemplate, on_delete=models.CASCADE, related_name="stages"
    )
    name = models.CharField(max_length=200)
    slug = models.SlugField(max_length=120)
    description = models.TextField(blank=True)
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["order", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["template", "slug"], name="unique_template_stage_slug"
            )
        ]
        indexes = [models.Index(fields=["template", "order"])]


class EventTaskTemplate(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    stage = models.ForeignKey(
        EventStageTemplate, on_delete=models.CASCADE, related_name="tasks"
    )
    title = models.CharField(max_length=300)
    description = models.TextField(blank=True)
    days_before_event = models.IntegerField(blank=True, null=True)
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["order", "id"]
        indexes = [models.Index(fields=["stage", "order"])]


class EventBudgetItemTemplate(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    stage = models.ForeignKey(
        EventStageTemplate, on_delete=models.CASCADE, related_name="budget_items"
    )
    category = models.CharField(max_length=120)
    item = models.CharField(max_length=300)
    estimated_cost = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    notes = models.TextField(blank=True)
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["order", "id"]
        indexes = [models.Index(fields=["stage", "order"])]


class EventVendorRequirementTemplate(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    stage = models.ForeignKey(
        EventStageTemplate, on_delete=models.CASCADE, related_name="vendor_requirements"
    )
    category = models.CharField(max_length=120)
    title = models.CharField(max_length=300)
    description = models.TextField(blank=True)
    minimum_budget = models.DecimalField(
        max_digits=14, decimal_places=2, blank=True, null=True
    )
    maximum_budget = models.DecimalField(
        max_digits=14, decimal_places=2, blank=True, null=True
    )
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["order", "id"]
        indexes = [models.Index(fields=["stage", "category"])]


class EventQuestionTemplate(models.Model):
    class AnswerType(models.TextChoices):
        TEXT = "text", "Text"
        BOOLEAN = "boolean", "Yes/No"
        NUMBER = "number", "Number"
        DATE = "date", "Date"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    stage = models.ForeignKey(
        EventStageTemplate, on_delete=models.CASCADE, related_name="questions"
    )
    prompt = models.CharField(max_length=500)
    help_text = models.TextField(blank=True)
    answer_type = models.CharField(
        max_length=20, choices=AnswerType.choices, default=AnswerType.TEXT
    )
    is_required = models.BooleanField(default=False)
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["order", "id"]
        indexes = [models.Index(fields=["stage", "order"])]


# ---------------------------------------------------------------------------
# Workspace instance models — created from templates per event
# ---------------------------------------------------------------------------


class EventStage(models.Model):
    class Status(models.TextChoices):
        NOT_STARTED = "not_started", "Not started"
        IN_PROGRESS = "in_progress", "In progress"
        COMPLETED = "completed", "Completed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    event = models.ForeignKey(
        Event, on_delete=models.CASCADE, related_name="workspace_stages"
    )
    template_stage = models.ForeignKey(
        EventStageTemplate, on_delete=models.SET_NULL, blank=True, null=True
    )
    name = models.CharField(max_length=200)
    slug = models.SlugField(max_length=120)
    description = models.TextField(blank=True)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.NOT_STARTED
    )
    order = models.PositiveIntegerField(default=0)
    version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["order", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["event", "slug"], name="unique_event_stage_slug"
            )
        ]
        indexes = [
            models.Index(fields=["event", "order"]),
            models.Index(fields=["event", "status"]),
        ]


class EventTask(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        IN_PROGRESS = "in_progress", "In progress"
        COMPLETED = "completed", "Completed"
        BLOCKED = "blocked", "Blocked"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    event = models.ForeignKey(
        Event, on_delete=models.CASCADE, related_name="workspace_tasks"
    )
    stage = models.ForeignKey(
        EventStage, on_delete=models.CASCADE, related_name="tasks"
    )
    title = models.CharField(max_length=300)
    description = models.TextField(blank=True)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.PENDING
    )
    due_date = models.DateField(blank=True, null=True)
    assigned_to = models.CharField(max_length=200, blank=True)
    notes = models.TextField(blank=True)
    order = models.PositiveIntegerField(default=0)
    version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["stage__order", "order", "id"]
        indexes = [
            models.Index(fields=["event", "status"]),
            models.Index(fields=["event", "due_date"]),
            models.Index(fields=["stage", "order"]),
        ]


class EventBudgetItem(models.Model):
    class Status(models.TextChoices):
        PLANNED = "planned", "Planned"
        QUOTED = "quoted", "Quoted"
        PAID = "paid", "Paid"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    event = models.ForeignKey(
        Event, on_delete=models.CASCADE, related_name="workspace_budget_items"
    )
    stage = models.ForeignKey(
        EventStage, on_delete=models.CASCADE, related_name="budget_items"
    )
    category = models.CharField(max_length=120)
    item = models.CharField(max_length=300)
    estimated_cost = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    actual_cost = models.DecimalField(
        max_digits=14, decimal_places=2, blank=True, null=True
    )
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.PLANNED
    )
    notes = models.TextField(blank=True)
    order = models.PositiveIntegerField(default=0)
    version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["stage__order", "order", "id"]
        indexes = [
            models.Index(fields=["event", "category"]),
            models.Index(fields=["event", "status"]),
            models.Index(fields=["stage", "order"]),
        ]


class EventVendorRequirement(models.Model):
    class Status(models.TextChoices):
        OPEN = "open", "Open"
        SHORTLISTED = "shortlisted", "Shortlisted"
        BOOKED = "booked", "Booked"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    event = models.ForeignKey(
        Event, on_delete=models.CASCADE, related_name="workspace_vendor_requirements"
    )
    stage = models.ForeignKey(
        EventStage, on_delete=models.CASCADE, related_name="vendor_requirements"
    )
    assigned_vendor = models.ForeignKey(
        "vendors.VendorProfile", on_delete=models.SET_NULL, blank=True, null=True
    )
    category = models.CharField(max_length=120)
    title = models.CharField(max_length=300)
    description = models.TextField(blank=True)
    minimum_budget = models.DecimalField(
        max_digits=14, decimal_places=2, blank=True, null=True
    )
    maximum_budget = models.DecimalField(
        max_digits=14, decimal_places=2, blank=True, null=True
    )
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.OPEN
    )
    notes = models.TextField(blank=True)
    order = models.PositiveIntegerField(default=0)
    version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["stage__order", "order", "id"]
        indexes = [
            models.Index(fields=["event", "status"]),
            models.Index(fields=["event", "category"]),
            models.Index(fields=["stage", "order"]),
        ]


class EventQuestionAnswer(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    event = models.ForeignKey(
        Event, on_delete=models.CASCADE, related_name="workspace_answers"
    )
    stage = models.ForeignKey(
        EventStage, on_delete=models.CASCADE, related_name="answers"
    )
    question_template = models.ForeignKey(
        EventQuestionTemplate, on_delete=models.SET_NULL, blank=True, null=True
    )
    question = models.CharField(max_length=500)
    answer = models.JSONField(blank=True, null=True)
    version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["stage__order", "question"]
        indexes = [models.Index(fields=["event", "stage"])]


class EventTimelineItem(models.Model):
    class Status(models.TextChoices):
        PLANNED = "planned", "Planned"
        COMPLETED = "completed", "Completed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    event = models.ForeignKey(
        Event, on_delete=models.CASCADE, related_name="workspace_timeline_items"
    )
    stage = models.ForeignKey(
        EventStage,
        on_delete=models.CASCADE,
        related_name="timeline_items",
        blank=True,
        null=True,
    )
    title = models.CharField(max_length=300)
    scheduled_at = models.DateTimeField(blank=True, null=True)
    location = models.CharField(max_length=300, blank=True)
    description = models.TextField(blank=True)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.PLANNED
    )
    order = models.PositiveIntegerField(default=0)
    version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["scheduled_at", "order", "id"]
        indexes = [
            models.Index(fields=["event", "scheduled_at"]),
            models.Index(fields=["event", "status"]),
        ]


class EventDocument(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    event = models.ForeignKey(
        Event, on_delete=models.CASCADE, related_name="workspace_documents"
    )
    stage = models.ForeignKey(
        EventStage,
        on_delete=models.CASCADE,
        related_name="documents",
        blank=True,
        null=True,
    )
    title = models.CharField(max_length=300)
    document_type = models.CharField(max_length=100, blank=True)
    file_url = models.URLField(validators=[validate_secure_url])
    notes = models.TextField(blank=True)
    version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["event", "document_type"])]
