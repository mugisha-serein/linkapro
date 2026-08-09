# Add a full account-status column to the identity User model.
#
# Previously the Django repository persisted only the is_active/is_verified
# flag pair, which cannot distinguish SUSPENDED/LOCKED from DEACTIVATED (nor
# their *_PENDING_VERIFICATION variants). This column stores the domain
# AccountStatus value so restricted statuses survive save/reload round-trips.
#
# Legacy rows keep a blank value; the repository falls back to the
# is_active/is_verified flags when reading them, so no data backfill is needed.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("identity", "0014_encrypt_totp_secret"),
    ]

    operations = [
        migrations.AddField(
            model_name="user",
            name="status",
            field=models.CharField(blank=True, default="", max_length=40),
        ),
    ]
