"""
Integration test settings.

Uses a SEPARATE PostgreSQL database for integration testing (not the
production ``linkapro`` database).  Both the test process and the Celery
worker subprocess connect to ``linkapro_celery_test``.

Celery tasks are NOT run in eager mode.
"""

import os

if not os.environ.get("DJANGO_SECRET_KEY"):
    os.environ["DJANGO_SECRET_KEY"] = "integration-test-secret-key-do-not-use-in-production"

from .base import *

# ── Core ───────────────────────────────────────────────────────────
DEBUG = True
ALLOWED_HOSTS = ["*"]

# ── Database ───────────────────────────────────────────────────────
# Both the test process and the worker subprocess use the SAME database.
# The conftest creates this database by cloning from ``linkapro``.
INTEGRATION_DB_NAME = os.environ.get("INTEGRATION_DB_NAME", "linkapro_celery_test")

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "HOST": os.environ.get("DB_HOST", "localhost"),
        "PORT": os.environ.get("DB_PORT", "5432"),
        "NAME": INTEGRATION_DB_NAME,
        "USER": os.environ.get("DB_USER", "linkapro_admin"),
        "PASSWORD": os.environ.get("DB_PASSWORD", "linkapro_support"),
        "TEST": {
            # Same name so --reuse-db keeps the conftest-created database.
            "NAME": INTEGRATION_DB_NAME,
        },
    }
}

# ── Auth speed-ups ────────────────────────────────────────────────
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.MD5PasswordHasher",
]

# ── Email ──────────────────────────────────────────────────────────
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"

# ── Tokens ─────────────────────────────────────────────────────────
TOKEN_ENV = "integration_test"
PASSWORD_RESET_HASH_KEY = "integration-test-password-reset-hash-key"
MFA_REPLAY_HMAC_KEY = "integration-test-mfa-replay-hmac-key"
EMAIL_VERIFICATION_CODE_HASH_KEY = "integration-test-email-verification-code-hash-key"

# ── Celery & Redis ────────────────────────────────────────────────
REDIS_URL = os.environ.get("REDIS_URL", "redis://localhost:6379/15")
CELERY_BROKER_URL = REDIS_URL
CELERY_RESULT_BACKEND = REDIS_URL
CELERY_WORKER_PREFETCH_MULTIPLIER = 1
CELERY_TASK_ACKS_LATE = True
CELERY_BEAT_SCHEDULE = {}
