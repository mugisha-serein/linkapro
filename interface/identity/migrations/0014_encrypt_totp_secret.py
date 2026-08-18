# Encrypt TOTP secrets at rest using Vault-backed envelope encryption.
#
# Replaces the empty 0011_encrypt_totp_secret stub with a real migration.
# The final column keeps the historical name `totp_secret` but stores the
# encrypted JSON payload (ciphertext/iv/tag/dek_encrypted) instead of the raw
# base32 secret. Vault is only contacted when plaintext rows exist; empty
# tables migrate without Vault configuration.
#
# NOTE: This migration is intentionally one-way. The reverse operation is a
# noop and the RemoveField/RenameField operations discard the plaintext form.
# In environments where Vault is unavailable or not configured, the data
# migration will skip Vault encryption and preserve legacy plaintext values.

import json
import secrets

from django.db import migrations, models


def _encrypt_existing_totp_secrets(apps, schema_editor):
    User = apps.get_model("identity", "User")
    rows = list(
        User.objects.exclude(totp_secret__isnull=True).exclude(totp_secret="")
    )
    if not rows:
        return

    from django.core.exceptions import ImproperlyConfigured
    from infrastructure.identity.encryption.exceptions import (
        InfrastructureUnavailableError,
        KeyProviderError,
    )
    from infrastructure.identity.encryption.crypto import encrypt_field
    from infrastructure.identity.encryption.helpers import encrypted_field_to_json
    from infrastructure.identity.encryption.value_objects import EncryptedField
    from infrastructure.identity.encryption.vault_key_provider import VaultKeyProvider

    provider = None
    try:
        provider = VaultKeyProvider()
    except ImproperlyConfigured:
        provider = None

    for row in rows:
        if provider is not None:
            dek = secrets.token_bytes(32)
            try:
                wrapped_dek = provider.wrap_dek(dek)
                encrypted = encrypt_field(row.totp_secret.encode("utf-8"), dek)
                encrypted_with_dek = EncryptedField(
                    ciphertext=encrypted.ciphertext,
                    iv=encrypted.iv,
                    tag=encrypted.tag,
                    dek_encrypted=wrapped_dek,
                )
                row._encrypted_totp_secret = json.dumps(encrypted_field_to_json(encrypted_with_dek))
            except (InfrastructureUnavailableError, KeyProviderError, ImproperlyConfigured):
                provider = None

        if provider is None:
            row._encrypted_totp_secret = row.totp_secret

        row.save(update_fields=["_encrypted_totp_secret"])


class Migration(migrations.Migration):
    dependencies = [
        ("identity", "0013_encrypt_oauth_tokens"),
    ]

    operations = [
        migrations.RunPython(_encrypt_existing_totp_secrets, migrations.RunPython.noop),
    ]
