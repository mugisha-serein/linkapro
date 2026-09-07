"""Hash existing plaintext collaboration invitation tokens.

Collaboration invitation tokens are now stored as SHA-256 hex digests
instead of plaintext.  This migration hashes all existing plaintext tokens
in-place.

The hashing uses the same ``hash_token`` function from the domain layer,
which applies a pepper from Django settings (or a dev fallback).
"""

from django.db import migrations


def hash_existing_tokens(apps, schema_editor):
    """Hash all existing collaboration invitation tokens."""
    from django.conf import settings as django_settings
    from domain.events.collaboration.invitation import hash_token

    CollaboratorInvitation = apps.get_model("events", "CollaboratorInvitation")

    pepper = getattr(django_settings, "COLLABORATION_INVITATION_HASH_KEY", "")
    if not pepper:
        pepper = "linkapro-collab-invitation-dev-pepper"

    # Process in batches to avoid memory issues with large tables.
    batch_size = 500
    total_hashed = 0

    while True:
        # Find tokens that look like plaintext (not 64-char hex hashes).
        # A SHA-256 hex digest is exactly 64 lowercase hex characters.
        # A plaintext token from secrets.token_urlsafe(32) is 43 URL-safe chars.
        # We identify hashes by their length and character set.
        candidates = list(
            CollaboratorInvitation.objects.exclude(token="")
            .exclude(token__regex=r"^[0-9a-f]{64}$")[:batch_size]
        )

        if not candidates:
            break

        for invitation in candidates:
            invitation.token = hash_token(invitation.token, pepper)
            invitation.save(update_fields=["token"])

        total_hashed += len(candidates)

        if len(candidates) < batch_size:
            break

    if total_hashed > 0:
        print(f"  Hashed {total_hashed} collaboration invitation tokens.")


def reverse_hash(apps, schema_editor):
    """Reverse migration is not possible — hashes are one-way.

    We set all tokens to empty string to invalidate them.  Affected
    users will need to be re-invited.
    """
    CollaboratorInvitation = apps.get_model("events", "CollaboratorInvitation")
    count = CollaboratorInvitation.objects.exclude(token="").update(token="")
    if count > 0:
        print(f"  Invalidated {count} tokens (reverse migration — re-invite required).")


class Migration(migrations.Migration):

    dependencies = [
        ("events", "0028_collaboration_invitation_revoked"),
    ]

    operations = [
        migrations.RunPython(hash_existing_tokens, reverse_hash),
    ]
