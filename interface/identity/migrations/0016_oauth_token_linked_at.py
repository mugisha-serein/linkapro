# Add a linked_at timestamp to the identity OAuthToken model.
#
# The domain OAuthToken.link_to() validates its occurred_at parameter but
# used to discard it. This column persists the last (re)link time. Legacy rows
# keep NULL; the domain entity defaults the field to None, so no backfill is
# needed.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("identity", "0015_user_status"),
    ]

    operations = [
        migrations.AddField(
            model_name="oauthtoken",
            name="linked_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
