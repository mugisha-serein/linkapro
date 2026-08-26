"""Add ChecklistReminder model for tracking checklist reminder delivery.

Idempotent reminder scheduling: each (checklist, recipient, window_type)
combination can only be sent once.
"""

import django.db.models.deletion
import uuid
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("events", "0025_checklist_status_soft_delete"),
        ("identity", "__first__"),
    ]

    operations = [
        migrations.CreateModel(
            name="ChecklistReminder",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4,
                        editable=False,
                        primary_key=True,
                        serialize=False,
                    ),
                ),
                (
                    "window_type",
                    models.CharField(
                        choices=[
                            ("7d", "7 days before"),
                            ("3d", "3 days before"),
                            ("1d", "1 day before"),
                            ("due", "Due date"),
                        ],
                        max_length=10,
                    ),
                ),
                ("sent_at", models.DateTimeField(default=django.utils.timezone.now)),
                ("created_at", models.DateTimeField(default=django.utils.timezone.now)),
                (
                    "checklist",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="reminders",
                        to="events.checklist",
                    ),
                ),
                (
                    "event",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="checklist_reminders",
                        to="events.event",
                    ),
                ),
                (
                    "recipient",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="checklist_reminders",
                        to="identity.user",
                    ),
                ),
            ],
            options={
                "indexes": [
                    models.Index(
                        fields=["checklist", "window_type"],
                        name="events_checkli_checkli_window__idx",
                    ),
                    models.Index(
                        fields=["event", "window_type"],
                        name="events_checkli_event_window__idx",
                    ),
                    models.Index(
                        fields=["recipient"],
                        name="events_checkli_recipient_idx",
                    ),
                ],
                "constraints": [
                    models.UniqueConstraint(
                        fields=("checklist", "recipient", "window_type"),
                        name="unique_checklist_reminder_per_window",
                    ),
                ],
            },
        ),
    ]
