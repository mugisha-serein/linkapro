"""
Local development settings.

Builds on :mod:`interface.settings.base` and only adjusts what local
development needs: permissive hosts, local Postgres/Redis defaults,
localhost CORS, and a local cache backend. Production-grade validation is
deliberately skipped here.
"""

import os

from interface.common.redis_config import redis_ssl_options, redis_uses_tls

from .base import *
from .base import _csv_env

# ---------------------------------------------------------------------------
# Core
# ---------------------------------------------------------------------------
DEBUG = True
ALLOWED_HOSTS = ["*"]

# ---------------------------------------------------------------------------
# Database
# ---------------------------------------------------------------------------
# Uses DATABASE_URL when present. Falls back to DB_* only when all required
# values are provided. Otherwise base.py uses local SQLite for a no-friction boot.
if not os.environ.get("DATABASE_URL") and all(
    os.environ.get(name) for name in ["DB_NAME", "DB_USER", "DB_PASSWORD", "DB_HOST"]
):
    DATABASES["default"] = {
        "ENGINE": "django.db.backends.postgresql",
        "HOST": os.environ.get("DB_HOST"),
        "PORT": os.environ.get("DB_PORT", "5432"),
        "NAME": os.environ.get("DB_NAME"),
        "USER": os.environ.get("DB_USER"),
        "PASSWORD": os.environ.get("DB_PASSWORD"),
    }

# ---------------------------------------------------------------------------
# Redis & Celery
# ---------------------------------------------------------------------------
# Override with localhost Redis (production may use managed Redis). The base
# helper keeps the broker, result backend, and TLS flags consistent.
REDIS_URL = os.environ.get("REDIS_URL", "redis://localhost:6379/0")

# Set Celery broker and result backend from REDIS_URL.
# Note: _configure_celery_redis() from base.py modifies base.py's globals,
# not this module's, so we set the values directly here.
CELERY_BROKER_URL = REDIS_URL
CELERY_RESULT_BACKEND = REDIS_URL

# ---------------------------------------------------------------------------
# Cache
# ---------------------------------------------------------------------------
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": REDIS_URL,
        **(
            {"OPTIONS": redis_ssl_options(REDIS_URL)}
            if redis_uses_tls(REDIS_URL)
            else {}
        ),
    }
}

# ---------------------------------------------------------------------------
# CORS & CSRF
# ---------------------------------------------------------------------------
# Allow requests from the localhost frontend.
CORS_ALLOWED_ORIGINS = _csv_env(
    "CORS_ALLOWED_ORIGINS",
    "http://localhost:3000,http://127.0.0.1:3000",
)
CSRF_TRUSTED_ORIGINS = _csv_env(
    "CSRF_TRUSTED_ORIGINS",
    ",".join(CORS_ALLOWED_ORIGINS),
)

# ---------------------------------------------------------------------------
# App URLs & token environment
# ---------------------------------------------------------------------------
FRONTEND_URL = os.environ.get("FRONTEND_URL", "http://localhost:3000")
FASTAPI_INTERNAL_URL = os.environ.get("FASTAPI_INTERNAL_URL", "http://localhost:8001")
TOKEN_ENV = os.environ.get("TOKEN_ENV", "development")
