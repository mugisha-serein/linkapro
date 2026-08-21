"""Django ORM models for the event-planning interface layer.

This module contains two distinct groups of models:

**Legacy CRUD models** (``Event``, ``Checklist``, ``ChecklistItem``,
``BudgetLine``, ``GuestEntry``, ``TimelineBlock``)
    These mirror the domain entities in ``domain.events.*`` and were the
    original persistence layer before DDD was adopted.  They are kept for
    backward compatibility; new business logic should go through the
    domain layer and its repository interfaces.

**Workspace models** (``EventStage``, ``EventTask``, ``EventBudgetItem``,
``EventVendorRequirement``, ``EventQuestionAnswer``, ``EventTimelineItem``,
``EventDocument``) and their template counterparts
    These models live intentionally *outside* the DDD boundary.  They
    support the collaborative event-planning workspace UI and carry
    interface-layer concerns such as:

    * ``version`` fields for optimistic concurrency (CAS)
    * ``select_for_update()`` locking in views
    * Pagination-aware serializers
    * Template-based workspace generation

    The workspace models do **not** have corresponding domain entities,
    repository interfaces, or application-layer handlers.  They are
    queried and mutated directly by the DRF views and workspace service.
    If business invariants arise that need enforcement beyond the
    interface layer, introduce domain entities and repository interfaces
    at that point — do not retrofit them speculatively.

**Supporting models** (``EventTemplate``, ``EventStageTemplate``, etc.)
    Template definitions used by the workspace generator to bootstrap
    new events.  Also interface-layer only.

**Outbox / audit models** (``EventActivityLog``,
``EventDomainEventOutbox``)
    Cross-cutting infrastructure that persists regardless of the DDD
    boundary.
"""

import uuid
from urllib.parse import urlparse

from django.conf import settings as django_settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from interface.identity.models import User

# ------------------------------------------- HTTPS + Cloudinary URL validator
ALLOWED_URL_SCHEMES = ("https",)
ALLOWED_URL_HOSTS = (
    "res.cloudinary.com",  # Cloudinary default
    "media.cloudinary.com",  # Cloudinary media
)


def validate_secure_url(value: str) -> None:
    """Reject non-HTTPS URLs and (optionally) non-whitelisted hosts.

    If ``ALLOWED_URL_HOSTS`` is non-empty only those hosts are accepted.
    Set ``ALLOWED_URL_HOSTS`` to an empty tuple to allow any HTTPS host.
    """
    if not value:
        return
    parsed = urlparse(value)
    if parsed.scheme not in ALLOWED_URL_SCHEMES:
        raise ValidationError(
            "Only HTTPS URLs are allowed.",
            code="insecure_url",
        )
    if ALLOWED_URL_HOSTS and parsed.hostname not in ALLOWED_URL_HOSTS:
        raise ValidationError(
            f"URL host must be one of: {', '.join(ALLOWED_URL_HOSTS)}",
            code="disallowed_host",
        )


class Event(models.Model):
    class EventType(models.TextChoices):
        WEDDING = "wedding"
        TRAVEL = "travel"
        CORPORATE = "corporate"
        OTHER = "other"

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        ACTIVE = "active", "Active"
        COMPLETED = "completed", "Completed"
        ARCHIVED = "archived", "Archived"
        CANCELLED = "cancelled", "Cancelled"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    planner = models.ForeignKey(User, on_delete=models.CASCADE, related_name="events")
    name = models.CharField(max_length=200)
    event_type = models.CharField(max_length=20, choices=EventType.choices)
    event_date = models.DateField()
    venue = models.CharField(max_length=300, blank=True, null=True)
    expected_guests = models.PositiveIntegerField(default=0)
    total_budget = models.DecimalField(max_digits=12, decimal_places=2, default=0.00)
    currency = models.CharField(
        max_length=3,
        default=getattr(django_settings, "DEFAULT_CURRENCY", "RWF"),
        help_text="ISO 4217 currency code for budget amounts.",
    )
    country = models.CharField(
        max_length=100,
        default=getattr(django_settings, "DEFAULT_EVENT_COUNTRY", "Rwanda"),
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.DRAFT,
        db_index=True,
    )
    is_deleted = models.BooleanField(default=False, db_index=True)
    deleted_at = models.DateTimeField(null=True, blank=True)
    template_version = models.PositiveIntegerField(
        default=0,
        help_text="Version of the EventTemplate used to generate the workspace. 0 = no workspace generated yet.",
    )
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["planner", "is_deleted"]),
        ]

    def __str__(self):
        return f"{self.name} ({self.planner.email})"


class EventCollaborator(models.Model):
    """Grants role-based access to an event for users other than the owner.

    Roles:
        ``owner``      — the original planner (implicit, not stored as a
                         collaborator row but enforced via ``Event.planner``).
        ``co_planner`` — full read/write access to the event workspace.
        ``vendor_read`` — read-only access to the event workspace; the
                         ``vendor_profile`` FK links the collaborator to
                         their vendor profile for scoping.
    """

    class Role(models.TextChoices):
        CO_PLANNER = "co_planner", "Co-planner"
        VENDOR_READ = "vendor_read", "Vendor (read-only)"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    event = models.ForeignKey(
        Event, on_delete=models.CASCADE, related_name="collaborators"
    )
    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="event_collaborations"
    )
    role = models.CharField(
        max_length=20, choices=Role.choices, default=Role.CO_PLANNER
    )
    # Optional — links a ``vendor_read`` collaborator to their vendor profile
    # so the UI can scope what they see.
    vendor_profile = models.ForeignKey(
        "vendors.VendorProfile",
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="event_collaborations",
    )
    invited_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, related_name="event_invitations"
    )
    is_active = models.BooleanField(
        default=True,
        db_index=True,
        help_text="Soft-delete flag. Inactive collaborators are excluded from normal queries.",
    )
    removed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["event", "user"],
                name="unique_event_collaborator",
                condition=models.Q(is_active=True),
            ),
        ]
        indexes = [
            models.Index(fields=["event", "role", "is_active"]),
            models.Index(fields=["user"]),
        ]

    def __str__(self):
        status = "active" if self.is_active else "removed"
        return f"{self.user.email} → {self.event.name} ({self.role}, {status})"


class EventVendorAssignment(models.Model):
    class Status(models.TextChoices):
        SHORTLISTED = "shortlisted"
        CONTACTED = "contacted"
        BOOKED = "booked"
        REJECTED = "rejected"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    event = models.ForeignKey(
        Event, on_delete=models.CASCADE, related_name="vendor_assignments"
    )
    vendor = models.ForeignKey(
        "vendors.VendorProfile",
        on_delete=models.CASCADE,
        related_name="event_assignments",
    )
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.SHORTLISTED
    )
    notes = models.TextField(blank=True, null=True)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["event", "vendor"], name="unique_event_vendor_assignment"
            ),
        ]
        indexes = [
            models.Index(fields=["event", "status"]),
            models.Index(fields=["vendor"]),
        ]

    def __str__(self):
        return f"{self.vendor.business_name} for {self.event.name}"


class Checklist(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    event = models.ForeignKey(
        Event, on_delete=models.CASCADE, related_name="checklists"
    )
    name = models.CharField(max_length=200)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.name} - {self.event.name}"


class ChecklistItem(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending"
        IN_PROGRESS = "in_progress"
        COMPLETED = "completed"
        BLOCKED = "blocked"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    checklist = models.ForeignKey(
        Checklist, on_delete=models.CASCADE, related_name="items"
    )
    description = models.TextField()
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.PENDING
    )
    due_date = models.DateField(blank=True, null=True)
    assigned_to = models.CharField(max_length=200, blank=True, null=True)
    order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["order"]

    def __str__(self):
        return self.description[:50]


class BudgetLine(models.Model):
    class Category(models.TextChoices):
        VENUE = "venue"
        CATERING = "catering"
        PHOTOGRAPHY = "photography"
        DECOR = "decor"
        ENTERTAINMENT = "entertainment"
        TRANSPORTATION = "transportation"
        ATTIRE = "attire"
        OTHER = "other"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    event = models.ForeignKey(
        Event, on_delete=models.CASCADE, related_name="budget_lines"
    )
    category = models.CharField(max_length=20, choices=Category.choices)
    description = models.CharField(max_length=300)
    estimated_cost = models.DecimalField(max_digits=12, decimal_places=2)
    actual_cost = models.DecimalField(
        max_digits=12, decimal_places=2, blank=True, null=True
    )
    currency = models.CharField(
        max_length=3,
        default="",
        blank=True,
        help_text="ISO 4217 code. Empty means inherit from parent event.",
    )
    notes = models.TextField(blank=True, null=True)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.category}: {self.description}"


class GuestEntry(models.Model):
    class RSVPStatus(models.TextChoices):
        PENDING = "pending"
        ACCEPTED = "accepted"
        DECLINED = "declined"
        MAYBE = "maybe"

    class DietaryRestriction(models.TextChoices):
        NONE = "none"
        VEGETARIAN = "vegetarian"
        VEGAN = "vegan"
        GLUTEN_FREE = "gluten_free"
        HALAL = "halal"
        KOSHER = "kosher"
        OTHER = "other"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="guests")
    full_name = models.CharField(max_length=200)
    # Plaintext fields — kept in sync by the repository for backward compat.
    # New writes go through envelope encryption; reads fall back to these
    # when the encrypted payload is absent (pre-migration rows).
    email = models.EmailField(blank=True, null=True)
    phone = models.CharField(max_length=30, blank=True, null=True)
    # Vault-backed envelope encryption fields.
    encrypted_email = models.JSONField(blank=True, null=True)
    encrypted_phone = models.JSONField(blank=True, null=True)
    dek_encrypted = models.BinaryField(blank=True, null=True)
    rsvp_status = models.CharField(
        max_length=20, choices=RSVPStatus.choices, default=RSVPStatus.PENDING
    )
    dietary_restrictions = models.JSONField(default=list)  # store list of strings
    plus_one = models.BooleanField(default=False)
    table_assignment = models.CharField(max_length=50, blank=True, null=True)
    notes = models.TextField(blank=True, null=True)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.full_name


class GuestInvitation(models.Model):
    """Tracks the invitation lifecycle for a guest.

    When a planner sends an RSVP invitation, a GuestInvitation record
    is created (or updated) to track delivery status, reminder cadence,
    and the public RSVP token the guest uses to respond.
    """

    class Status(models.TextChoices):
        NOT_SENT = "not_sent"
        QUEUED = "queued"
        SENT = "sent"
        DELIVERED = "delivered"
        BOUNCED = "bounced"
        REMINDER_SENT = "reminder_sent"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    guest = models.OneToOneField(
        GuestEntry, on_delete=models.CASCADE, related_name="invitation"
    )
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.NOT_SENT
    )
    rsvp_token = models.CharField(
        max_length=64,
        unique=True,
        db_index=True,
        help_text="Public token the guest uses to view and submit their RSVP.",
    )
    sent_at = models.DateTimeField(null=True, blank=True)
    delivered_at = models.DateTimeField(null=True, blank=True)
    last_reminder_at = models.DateTimeField(null=True, blank=True)
    reminder_count = models.PositiveIntegerField(default=0)
    max_reminders = models.PositiveIntegerField(
        default=3,
        help_text="Maximum number of reminders to send before stopping.",
    )
    opened_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text="When the guest first opened the RSVP link.",
    )
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["status"]),
            models.Index(fields=["rsvp_token"]),
        ]

    def __str__(self):
        return f"Invitation for {self.guest.full_name} ({self.status})"


class TimelineBlock(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    event = models.ForeignKey(
        Event, on_delete=models.CASCADE, related_name="timeline_blocks"
    )
    title = models.CharField(max_length=200)
    start_time = models.DateTimeField()
    end_time = models.DateTimeField()
    description = models.TextField(blank=True, null=True)
    location = models.CharField(max_length=300, blank=True, null=True)
    order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["order"]

    def __str__(self):
        return f"{self.title} ({self.start_time.strftime('%H:%M')} - {self.end_time.strftime('%H:%M')})"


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


class EventActivityLog(models.Model):
    """Immutable audit trail for event mutations.

    ``actor`` uses ``on_delete=PROTECT`` so that deleting a user cannot
    destroy the audit history.  ``actor_email`` is stored alongside the
    FK as a denormalised snapshot — it survives even if the user record
    is eventually removed through a hard-delete override.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    event = models.ForeignKey(
        Event, on_delete=models.CASCADE, related_name="workspace_activity"
    )
    actor = models.ForeignKey(User, on_delete=models.PROTECT, blank=True, null=True)
    actor_email = models.EmailField(blank=True, null=True)
    action = models.CharField(max_length=100)
    entity_type = models.CharField(max_length=100, blank=True)
    entity_id = models.UUIDField(blank=True, null=True)
    details = models.JSONField(default=dict, blank=True)
    is_archived = models.BooleanField(
        default=False,
        db_index=True,
        help_text="Soft-delete flag. Archived logs are excluded from normal queries.",
    )
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["event", "-created_at"]),
            models.Index(fields=["event", "action"]),
            models.Index(fields=["is_archived", "created_at"]),
        ]


class NotificationPreference(models.Model):
    """Per-user notification opt-in/out preferences.

    Defaults are ``True`` (opted-in) so existing users receive all
    notifications without a migration backfill.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.OneToOneField(
        User, on_delete=models.CASCADE, related_name="notification_preferences"
    )
    collaborator_invite = models.BooleanField(
        default=True,
        help_text="Receive email when invited as a collaborator.",
    )
    event_status_change = models.BooleanField(
        default=True,
        help_text="Receive email when an event's status changes.",
    )
    task_assigned = models.BooleanField(
        default=True,
        help_text="Receive email when a task is assigned to you.",
    )
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [models.Index(fields=["user"])]

    def __str__(self):
        return f"Notifications for {self.user.email}"


class EventDomainEventOutbox(models.Model):
    """Durable outbox for event-planning domain events.

    Each domain event is inserted into this table inside the same
    transaction as the aggregate mutation.  A Celery task picks up
    ``PENDING`` rows and publishes them (sends notifications, triggers
    projections, etc.).  This guarantees at-least-once delivery even
    when the process crashes between the commit and the side-effect.
    """

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        PROCESSING = "processing", "Processing"
        PUBLISHED = "published", "Published"
        FAILED = "failed", "Failed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4)
    event_id = models.UUIDField(unique=True)
    aggregate_id = models.UUIDField(db_index=True)
    event_type = models.CharField(max_length=120)
    payload = models.JSONField(default=dict)
    occurred_at = models.DateTimeField()
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.PENDING
    )
    attempts = models.PositiveIntegerField(default=0)
    last_error = models.TextField(blank=True, null=True)
    next_attempt_at = models.DateTimeField(null=True, blank=True)
    published_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(
                fields=["status", "next_attempt_at"],
                name="event_outbox_status_next_idx",
            ),
        ]
