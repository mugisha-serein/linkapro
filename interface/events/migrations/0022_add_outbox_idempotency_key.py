# Add idempotency_key to EventDomainEventOutbox for proper deduplication.

from django.db import migrations, models


def generate_idempotency_key(apps, schema_editor):
    """Set idempotency_key = event_id for existing rows (best-effort dedup)."""
    Outbox = apps.get_model("events", "EventDomainEventOutbox")
    for row in Outbox.objects.all():
        row.idempotency_key = f"{row.event_type}:{row.event_id}:{row.occurred_at}"
        row.save(update_fields=["idempotency_key"])


class Migration(migrations.Migration):
    dependencies = [
        ("events", "0021_remove_outbox_event_id_unique"),
    ]

    operations = [
        migrations.AddField(
            model_name="eventdomaineventoutbox",
            name="idempotency_key",
            field=models.CharField(
                max_length=255,
                null=True,
                blank=True,
                help_text="Unique key for idempotent dispatch: event_type:event_id:occurred_at",
            ),
        ),
        migrations.RunPython(generate_idempotency_key, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="eventdomaineventoutbox",
            name="idempotency_key",
            field=models.CharField(
                max_length=255,
                unique=True,
                help_text="Unique key for idempotent dispatch: event_type:event_id:occurred_at",
            ),
        ),
    ]
