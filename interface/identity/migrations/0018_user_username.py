# Optional username identifier on the User model.
#
# Normalised to lowercase by the domain Username value object. Uniqueness is
# enforced at the domain/repository layer; a DB unique constraint is deferred
# until login-by-username is implemented.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("identity", "0017_securityeventrecord"),
    ]

    operations = [
        migrations.AddField(
            model_name="user",
            name="username",
            field=models.CharField(blank=True, max_length=30, null=True),
        ),
    ]
