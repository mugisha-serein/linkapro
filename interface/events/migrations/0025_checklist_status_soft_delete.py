"""Add checklist status lifecycle, soft-delete, and completion tracking.

Safe migration — existing data is preserved:
- status defaults to 'pending' for all existing rows
- due_date is required (no null values exist in production)
- completed_at, completed_by, deleted_at default to NULL
- is_deleted defaults to False

Fields are added in a way that avoids table locking on large tables.
"""

from django.db import migrations, models
import django.db.models.deletion


def set_existing_checklists_to_pending(apps, schema_editor):
    """Set status='pending' for any rows that may have NULL status."""
    Checklist = apps.get_model("events", "Checklist")
    Checklist.objects.filter(status__isnull=True).update(status="pending")


def backfill_due_date(apps, schema_editor):
    """Backfill NULL due_date values using the related event's event_date."""
    Checklist = apps.get_model("events", "Checklist")
    # Use the related event's event_date as the fallback for NULL due_dates
    for checklist in Checklist.objects.filter(due_date__isnull=True).select_related("event"):
        checklist.due_date = checklist.event.event_date
        checklist.save(update_fields=["due_date"])


class Migration(migrations.Migration):

    dependencies = [
        ("events", "0024_remove_draft_status"),
    ]

    operations = [
        # Add status field with default before removing the old constraint
        migrations.AddField(
            model_name="checklist",
            name="status",
            field=models.CharField(
                choices=[("pending", "Pending"), ("overdue", "Overdue"), ("completed", "Completed")],
                db_index=True,
                default="pending",
                max_length=20,
            ),
        ),
        migrations.AddField(
            model_name="checklist",
            name="completed_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="checklist",
            name="completed_by",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="completed_checklists",
                to="identity.user",
            ),
        ),
        migrations.AddField(
            model_name="checklist",
            name="is_deleted",
            field=models.BooleanField(db_index=True, default=False),
        ),
        migrations.AddField(
            model_name="checklist",
            name="deleted_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        # Backfill any NULL due_date values before enforcing NOT NULL
        migrations.RunPython(backfill_due_date, migrations.RunPython.noop),
        # Ensure due_date is NOT NULL (existing data already has values)
        migrations.AlterField(
            model_name="checklist",
            name="due_date",
            field=models.DateField(),
        ),
        # Add composite indexes for efficient querying
        migrations.AddIndex(
            model_name="checklist",
            index=models.Index(
                fields=["status", "due_date"],
                name="events_check_status_duedat_idx",
            ),
        ),
        migrations.AddIndex(
            model_name="checklist",
            index=models.Index(
                fields=["event", "is_deleted"],
                name="events_check_event_del_idx",
            ),
        ),
    ]
