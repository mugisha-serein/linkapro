# Append-only security audit table for the identity domain.
#
# Backs domain/identity/security.SecurityEvent: login outcomes, password and
# email changes, MFA lifecycle, session revocation, role changes, and account
# lifecycle events. Rows are never updated or deleted; the repository only
# appends and lists.

import uuid

import django.db.models.deletion
import django.utils.timezone
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("identity", "0016_oauth_token_linked_at"),
    ]

    operations = [
        migrations.CreateModel(
            name="SecurityEventRecord",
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
                ("event_type", models.CharField(db_index=True, max_length=40)),
                ("severity", models.CharField(db_index=True, max_length=16)),
                ("occurred_at", models.DateTimeField(db_index=True)),
                (
                    "ip_address",
                    models.CharField(blank=True, max_length=64, null=True),
                ),
                ("user_agent", models.TextField(blank=True, null=True)),
                (
                    "device_label",
                    models.CharField(blank=True, max_length=255, null=True),
                ),
                ("details", models.JSONField(default=dict)),
                ("created_at", models.DateTimeField(default=django.utils.timezone.now)),
                (
                    "user",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="security_events",
                        to="identity.user",
                    ),
                ),
            ],
            options={
                "indexes": [
                    models.Index(
                        fields=["user", "-occurred_at"],
                        name="security_evt_user_occ_idx",
                    ),
                ],
            },
        ),
    ]
