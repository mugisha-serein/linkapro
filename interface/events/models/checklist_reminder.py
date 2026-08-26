"""Checklist reminder tracking model.

Tracks which reminders have been sent for each checklist to ensure
idempotent reminder scheduling. Each reminder window (7d, 3d, 1d, due-day)
can only be sent once per checklist per recipient.
"""

import uuid

from django.db import models
from django.utils import timezone

from interface.events.models.event import Checklist, Event
from interface.identity.models import User


class ChecklistReminder(models.Model):
    """Tracks sent reminders for checklists.

    A reminder is uniquely identified by (checklist, recipient, window_type).
    The unique constraint prevents duplicate sends on retry.
    """

    class WindowType(models.TextChoices):
        SEVEN_DAYS = "7d", "7 days before"
        THREE_DAYS = "3d", "3 days before"
        ONE_DAY = "1d", "1 day before"
        DUE_DAY = "due", "Due date"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    checklist = models.ForeignKey(
        Checklist,
        on_delete=models.CASCADE,
        related_name="reminders",
    )
    event = models.ForeignKey(
        Event,
        on_delete=models.CASCADE,
        related_name="checklist_reminders",
    )
    recipient = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="checklist_reminders",
    )
    window_type = models.CharField(
        max_length=10,
        choices=WindowType.choices,
    )
    sent_at = models.DateTimeField(default=timezone.now)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["checklist", "recipient", "window_type"],
                name="unique_checklist_reminder_per_window",
            ),
        ]
        indexes = [
            models.Index(fields=["checklist", "window_type"]),
            models.Index(fields=["event", "window_type"]),
            models.Index(fields=["recipient"]),
        ]

    def __str__(self):
        return (
            f"Reminder {self.window_type} for {self.checklist.name} "
            f"→ {self.recipient.email}"
        )
