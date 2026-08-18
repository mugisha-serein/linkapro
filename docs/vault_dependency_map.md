# Vault Dependency Map

This map documents every current place the Django/Celery code reads Vault configuration, calls Vault, or assumes Vault-backed envelope encryption exists. It is an audit note only; it does not prescribe or change behavior.

## Runtime Contract

The application uses HashiCorp Vault Transit as the key-encryption-key service for envelope encryption. Application code generates a per-record data encryption key (DEK), encrypts sensitive field data locally with AES-256-GCM, then asks Vault to wrap or unwrap that DEK through the Transit engine.

The central port is `infrastructure.identity.encryption.ports.IKeyProvider`. It exposes only `wrap_dek(dek: bytes) -> bytes` and `unwrap_dek(encrypted_dek: bytes) -> bytes`. It is used by the identity infrastructure to encrypt OAuth tokens, TOTP secrets, and pending OAuth-link payloads at rest.

## Direct Vault Client

`infrastructure/identity/encryption/vault_key_provider.py`

- Reads `settings.VAULT_ADDR`, `settings.VAULT_ROLE_ID`, `settings.VAULT_SECRET_ID`, and `settings.VAULT_TRANSIT_KEY_NAME` at construction time.
- Assumes `settings.VAULT_ADDR` is a string because it calls `.rstrip("/")` immediately.
- Authenticates with AppRole via `POST {VAULT_ADDR}/v1/auth/approle/login`.
- Sends `role_id` and `secret_id` in the AppRole login JSON payload.
- Caches the returned Vault token in memory on the provider instance.
- Calls Transit encrypt at `transit/encrypt/{VAULT_TRANSIT_KEY_NAME}` to wrap DEKs.
- Calls Transit decrypt at `transit/decrypt/{VAULT_TRANSIT_KEY_NAME}` to unwrap DEKs.
- Retries `wrap_dek` and `unwrap_dek` up to 3 attempts on `InfrastructureUnavailableError` with exponential backoff.
- On HTTP 403 from a Transit request, clears the cached token, re-authenticates once, and retries that request.
- Converts Vault request/auth failures into `InfrastructureUnavailableError`.

## Shared Crypto

`infrastructure/identity/encryption/crypto.py`

- Does not call Vault or read settings.
- Encrypts/decrypts bytes using AES-256-GCM and a caller-supplied plaintext DEK.
- Returns `EncryptedField` with `dek_encrypted=b""`; repositories fill the wrapped DEK after calling the key provider.

`infrastructure/identity/encryption/helpers.py`

- Serializes/deserializes `EncryptedField` values to JSON-safe dictionaries.
- Does not call Vault, but its JSON shape is assumed by all Vault-backed fields.

`infrastructure/identity/encryption/value_objects.py`

- Defines the immutable `EncryptedField` carrier (`ciphertext`, `iv`, `tag`, `dek_encrypted`).

`infrastructure/identity/encryption/exceptions.py`

- Defines `InfrastructureUnavailableError` and `KeyProviderError`, the error contract surfaced to callers and migrations.

## Identity Reuse

`infrastructure/identity/django_user_repository.py`

- Imports `VaultKeyProvider` from `infrastructure.identity.encryption`.
- `DjangoUserRepository.__init__` defaults to `VaultKeyProvider()` when no key provider is injected.
- Normal user save/load paths do not encrypt/decrypt with Vault.
- `set_totp_secret()`:
  - Generates a 32-byte DEK.
  - Calls `key_provider.wrap_dek(dek)`.
  - Encrypts the TOTP secret locally with AES-GCM.
  - Stores encrypted JSON in `User.totp_secret`.
- `get_totp_secret()`:
  - Reads encrypted JSON from `User.totp_secret`.
  - Calls `key_provider.unwrap_dek(encrypted.dek_encrypted)`.
  - Decrypts locally and returns a `TOTPSecret` value object.
- `clear_totp_secret()` does not call Vault; it clears the stored encrypted value.

`infrastructure/identity/django_oauth_token_repository.py`

- Imports `VaultKeyProvider` from `infrastructure.identity.encryption`.
- `DjangoOAuthTokenRepository.__init__` defaults to `VaultKeyProvider()` when no key provider is injected.
- `save()`:
  - Generates a 32-byte DEK.
  - Calls `key_provider.wrap_dek(dek)`.
  - Encrypts OAuth access and refresh tokens locally.
  - Stores encrypted token JSON and `dek_encrypted` on the OAuth token row.
- `_to_domain()`:
  - Calls `_decrypt_token()` for the access token and optionally the refresh token.
  - `_decrypt_token()` calls `key_provider.unwrap_dek(wrapped_dek)` and decrypts locally.

`infrastructure/identity/django_pending_oauth_link_store.py`

- Imports `VaultKeyProvider` from `infrastructure.identity.encryption`.
- `DjangoPendingOAuthLinkStore.__init__` defaults to `VaultKeyProvider()` when no key provider is injected.
- Encrypts pending OAuth auto-link payloads at rest and decrypts them on read with the same envelope pattern.

## Identity Data Migrations

`interface/identity/migrations/0013_encrypt_oauth_tokens.py`

- Adds `encrypted_access_token`, `encrypted_refresh_token`, and `dek_encrypted`.
- If any plaintext OAuth token row exists, imports and constructs `VaultKeyProvider` from `infrastructure.identity.encryption`.
- For every plaintext OAuth token row:
  - Generates a DEK.
  - Calls `key_provider.wrap_dek(dek)`.
  - Encrypts plaintext `access_token` and optional `refresh_token`.
  - Saves encrypted fields and `dek_encrypted`.
- Removes old plaintext `access_token` and `refresh_token` columns.
- If there are no plaintext rows to migrate, it returns before constructing Vault.

`interface/identity/migrations/0014_encrypt_totp_secret.py`

- If any user has a non-null, non-empty `totp_secret`, imports and constructs `VaultKeyProvider` from `infrastructure.identity.encryption`.
- For every plaintext TOTP row:
  - Generates a DEK.
  - Calls `key_provider.wrap_dek(dek)`.
  - Encrypts plaintext `totp_secret`.
  - Saves encrypted JSON into `_encrypted_totp_secret`.
- If no plaintext TOTP secrets exist, it returns before constructing Vault.

## Settings

`interface/settings/base.py`

- Reads:
  - `VAULT_ADDR = os.environ.get("VAULT_ADDR")`
  - `VAULT_ROLE_ID = os.environ.get("VAULT_ROLE_ID", "")`
  - `VAULT_SECRET_ID = os.environ.get("VAULT_SECRET_ID", "")`
  - `VAULT_TRANSIT_KEY_NAME = os.environ.get("VAULT_TRANSIT_KEY_NAME", "linkapro-encryption-kek")`
- Does not validate that Vault settings are present.
- Because `VAULT_ADDR` defaults to `None`, constructing `VaultKeyProvider` without an env value will fail before any network call.

`interface/settings/production.py`

- Fails at import time if any of `VAULT_ADDR`, `VAULT_ROLE_ID`, `VAULT_SECRET_ID`, or `VAULT_TRANSIT_KEY_NAME` is blank.
- Error text states they are required for production field encryption.
- This protects Django web and Celery processes configured with production settings from starting without Vault config.

`interface/settings/test.py`

- Defaults `VAULT_ADDR` to `http://localhost:8200`.
- Defaults `VAULT_TRANSIT_KEY_NAME` to `linkapro-encryption-kek`.
- Leaves `VAULT_ROLE_ID` and `VAULT_SECRET_ID` blank unless supplied.
- Tests that touch encrypted fields generally inject fake key providers, so the test settings do not imply a live Vault service.

## Containers And Environment

`docker-compose.yml`

- Passes `VAULT_ADDR`, `VAULT_ROLE_ID`, `VAULT_SECRET_ID`, and `VAULT_TRANSIT_KEY_NAME` into:
  - `django`
  - `celery_worker`
  - `celery_beat`
- Does not pass Vault settings into `fastapi`.
- The Django container runs migrations before starting Gunicorn, so identity migrations that need to encrypt existing plaintext rows may call Vault during container startup.
- Celery worker tasks can call Vault through the identity repositories.
- Celery beat receives Vault env even though its direct role is scheduling; this keeps settings import consistent under production fail-fast validation.

`Dockerfile.django`

- Does not read Vault env or install Vault CLI.
- Installs Python dependencies and runs the Django app as the `django` user.
- Runtime Vault access is through Python `requests`, not a system Vault binary.

`.env.example`

- Documents required local/prod Vault variables:
  - `VAULT_ADDR`
  - `VAULT_ROLE_ID`
  - `VAULT_SECRET_ID`
  - `VAULT_TRANSIT_KEY_NAME`
- Uses placeholder values, including the `linkapro-encryption-kek` default transit key.

`deploy/vault/scripts/bootstrap.sh`

- Enables the Transit secrets engine.
- Creates the Transit key `linkapro-encryption-kek`.
- Enables AppRole auth.
- Writes the `linkapro-encryption` policy from `deploy/vault/policies/linkapro-encryption.hcl`.
- Creates AppRole `linkapro-encryption-app` and prints its role ID and a one-time secret ID.

`scripts/vault-dev-setup.ps1`

- Local Windows equivalent of the bootstrap script (same key, policy, and role names).

## Test Coverage And Assumptions

`tests/interface/identity/test_email_settings.py`

- Production settings tests include Vault env in the happy-path environment.
- Verifies production import fails when `VAULT_ADDR` is absent.
- The suite does not currently test missing `VAULT_ROLE_ID`, `VAULT_SECRET_ID`, or `VAULT_TRANSIT_KEY_NAME` individually, but production settings check the same list.

`tests/interface/identity/test_views.py` and `tests/interface/identity/test_2fa.py`

- Patch identity service construction to use `DjangoUserRepository(key_provider=_KeyProvider())`.
- Cover MFA flows with encrypted TOTP storage without live Vault.

`tests/application/identity/test_google_oauth_new_signup.py`

- Uses `DjangoOAuthTokenRepository(key_provider=_KeyProvider())`.
- Verifies Google OAuth access and refresh tokens are not stored as raw plaintext.

`tests/interface/payments/` (removed)

- The payments bounded context (including its Vault-backed repository and webhook tests) has been removed from the codebase; identity is now the only consumer of the encryption stack.

## Operational Implications

- Any runtime path that constructs `VaultKeyProvider()` requires valid Django settings for Vault before the first encrypted field operation.
- Identity OAuth token save/load, pending OAuth-link store access, and TOTP secret set/get are Vault-dependent by default.
- Identity migrations 0013 and 0014 are Vault-dependent only when plaintext rows exist.
- Production settings intentionally fail fast if Vault config is missing, because production Django and Celery can touch encrypted fields.
- The default Transit key name is `linkapro-encryption-kek`. Environments that previously relied on the old `linkapro-payments-kek` default must set `VAULT_TRANSIT_KEY_NAME` to the old key name until their data is re-keyed.
