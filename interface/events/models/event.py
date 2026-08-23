"""Core event models — Event, collaborators, vendor assignments, checklists, budget, timeline."""

import uuid

from django.conf import settings as django_settings
from django.db import models
from django.utils import timezone

from interface.identity.models import User


class EventTypeConfig(models.Model):
    """Admin-managed event types. Only admins can create, update, or deactivate these."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    code = models.SlugField(
        max_length=50,
        unique=True,
        help_text="Unique identifier for the event type (e.g. 'wedding', 'corporate').",
    )
    label = models.CharField(
        max_length=100,
        help_text="Human-readable display name.",
    )
    description = models.TextField(blank=True, default="")
    is_active = models.BooleanField(
        default=True,
        db_index=True,
        help_text="Inactive types cannot be selected when creating events.",
    )
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["code"]
        verbose_name = "Event Type"
        verbose_name_plural = "Event Types"

    def __str__(self):
        return self.label

    @classmethod
    def active_codes(cls):
        """Return a set of all active event-type codes."""
        return set(
            cls.objects.filter(is_active=True).values_list("code", flat=True)
        )


class Event(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        ACTIVE = "active", "Active"
        COMPLETED = "completed", "Completed"
        ARCHIVED = "archived", "Archived"
        CANCELLED = "cancelled", "Cancelled"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    planner = models.ForeignKey(User, on_delete=models.CASCADE, related_name="events")
    name = models.CharField(max_length=200)
    event_type = models.CharField(max_length=50)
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
    class Priority(models.TextChoices):
        LOW = "low"
        MEDIUM = "medium"
        HIGH = "high"
        CRITICAL = "critical"

    class Category(models.TextChoices):
        VENUE = "venue"
        CATERING = "catering"
        PHOTOGRAPHY = "photography"
        DECOR = "decor"
        ENTERTAINMENT = "entertainment"
        TRANSPORTATION = "transportation"
        GUEST_MANAGEMENT = "guest_management"
        FINANCE = "finance"
        LOGISTICS = "logistics"
        OTHER = "other"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    event = models.ForeignKey(
        Event, on_delete=models.CASCADE, related_name="checklists"
    )
    name = models.CharField(max_length=200)
    due_date = models.DateField(blank=True, null=True)
    priority = models.CharField(
        max_length=20, choices=Priority.choices, default=Priority.MEDIUM
    )
    assigned_to = models.CharField(max_length=200, blank=True, null=True)
    category = models.CharField(
        max_length=30, choices=Category.choices, default=Category.OTHER
    )
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["event", "priority"]),
            models.Index(fields=["due_date"]),
        ]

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
