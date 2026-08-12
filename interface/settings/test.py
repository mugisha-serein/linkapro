"""
Test settings.

Builds on :mod:`interface.settings.base` and makes the suite fast and
deterministic: in-memory SQLite, fast password hashing, local memory email,
eager Celery, fixed identity keys, and a local (HTTP-accepting) Vault.
"""

import os

from .base import *
from .base import _non_negative_int_env, _positive_int_env

# ---------------------------------------------------------------------------
# Core
# ---------------------------------------------------------------------------
DEBUG = True
ALLOWED_HOSTS = ["*"]

# ---------------------------------------------------------------------------
# Database
# ---------------------------------------------------------------------------
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": ":memory:",
    }
}

# ---------------------------------------------------------------------------
# Auth speed-ups
# ---------------------------------------------------------------------------
# Disable password hashers for speed.
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.MD5PasswordHasher",
]

# ---------------------------------------------------------------------------
# Email
# ---------------------------------------------------------------------------
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"

# ---------------------------------------------------------------------------
# Tokens & timeouts (fixed, deterministic values)
# ---------------------------------------------------------------------------
SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=5),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=1),
    "ROTATE_REFRESH_TOKENS": False,
    "BLACKLIST_AFTER_ROTATION": False,
    "ALGORITHM": "HS256",
    "SIGNING_KEY": SECRET_KEY,
    "AUTH_HEADER_TYPES": ("Bearer",),
}
TOKEN_ENV = os.environ.get("TOKEN_ENV", "test")
PASSWORD_RESET_HASH_KEY = os.environ.get(
    "PASSWORD_RESET_HASH_KEY", "test-password-reset-hash-key"
)
MFA_REPLAY_HMAC_KEY = os.environ.get("MFA_REPLAY_HMAC_KEY", "test-mfa-replay-hmac-key")
EMAIL_VERIFICATION_CODE_HASH_KEY = os.environ.get(
    "EMAIL_VERIFICATION_CODE_HASH_KEY",
    "test-email-verification-code-hash-key",
)

# ---------------------------------------------------------------------------
# Celery & Redis
# ---------------------------------------------------------------------------
# Tasks run synchronously and never touch a real broker.
CELERY_TASK_ALWAYS_EAGER = True
CELERY_TASK_EAGER_PROPAGATES = True
CELERY_BROKER_URL = "memory://"
REDIS_URL = os.environ.get("REDIS_URL", "redis://localhost:6379/15")

# ---------------------------------------------------------------------------
# HashiCorp Vault (local HTTP instance allowed in tests)
# ---------------------------------------------------------------------------
VAULT_ADDR = os.environ.get("VAULT_ADDR", "http://localhost:8200")
VAULT_ROLE_ID = os.environ.get("VAULT_ROLE_ID", "")
VAULT_ROLE_ID_FILE = os.environ.get("VAULT_ROLE_ID_FILE", "")
VAULT_SECRET_ID = os.environ.get("VAULT_SECRET_ID", "")
VAULT_SECRET_ID_FILE = os.environ.get("VAULT_SECRET_ID_FILE", "")
VAULT_TRANSIT_KEY_NAME = os.environ.get(
    "VAULT_TRANSIT_KEY_NAME", "linkapro-payments-kek"
)
VAULT_AUTH_TIMEOUT_SECONDS = _positive_int_env("VAULT_AUTH_TIMEOUT_SECONDS", "10")
VAULT_REQUEST_TIMEOUT_SECONDS = _positive_int_env("VAULT_REQUEST_TIMEOUT_SECONDS", "15")
VAULT_TOKEN_RENEWAL_MARGIN_SECONDS = _non_negative_int_env(
    "VAULT_TOKEN_RENEWAL_MARGIN_SECONDS", "60"
)

# ---------------------------------------------------------------------------
# HMAC provider key (test-only fixed value)
# ---------------------------------------------------------------------------
PROVIDER_REFERENCE_HMAC_KEY = os.environ.get(
    "PROVIDER_REFERENCE_HMAC_KEY", "change-me-in-production"
)
