"""Audit and infrastructure models — activity log, notification prefs, event outbox."""

import uuid

from django.db import models
from django.utils import timezone

from interface.events.models.event import Event
from interface.identity.models import User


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
