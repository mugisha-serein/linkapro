"""
Shared Django settings foundation.

This module is imported by the environment-specific modules (development,
production, test). It contains every setting that is common to all
environments, grouped by functional area:

    - Environment helpers
    - Core Django (debug, secret key, hosts, apps, middleware)
    - Internationalization & time zone
    - Database
    - Authentication & passwords
    - Static & media
    - Document verification & media integrations
    - REST framework & API throttling
    - Abuse protection & account lockout
    - JSON web tokens & session security
    - Password recovery & email verification
    - Celery & Redis
    - Logging
    - CORS & CSRF
    - Email (SendGrid / SMTP)
    - External integrations (Google OAuth, reCAPTCHA, FastAPI, Vault)

Hardcoded constants are exposed as environment variables with the exact same
defaults, so behavior is unchanged unless the environment is configured.
"""

import os
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlparse

import dj_database_url
import structlog
from celery.schedules import crontab
from django.core.exceptions import ImproperlyConfigured

from interface.common.redis_config import (
    get_redis_url,
    redis_ssl_options,
    redis_uses_tls,
)

BASE_DIR = Path(__file__).resolve().parent.parent.parent.parent


# ---------------------------------------------------------------------------
# Environment helpers
# ---------------------------------------------------------------------------
def _csv_env(name: str, default: str = "") -> list[str]:
    raw_value = os.environ.get(name, default)
    return [item.strip() for item in raw_value.split(",") if item.strip()]


def _env_bool(name: str, default: bool) -> bool:
    raw_value = os.environ.get(name)
    if raw_value is None:
        return default
    return raw_value.strip().lower() == "true"


def _positive_int_env(name: str, default: str) -> int:
    raw_value = os.environ.get(name, default)
    try:
        value = int(raw_value)
    except (TypeError, ValueError) as exc:
        raise ImproperlyConfigured(f"{name} must be a positive integer") from exc
    if value <= 0:
        raise ImproperlyConfigured(f"{name} must be a positive integer")
    return value


def _non_negative_int_env(name: str, default: str) -> int:
    raw_value = os.environ.get(name, default)
    try:
        value = int(raw_value)
    except (TypeError, ValueError) as exc:
        raise ImproperlyConfigured(f"{name} must be a non-negative integer") from exc
    if value < 0:
        raise ImproperlyConfigured(f"{name} must be a non-negative integer")
    return value


# ---------------------------------------------------------------------------
# Core Django
# ---------------------------------------------------------------------------
DEBUG = _env_bool("DJANGO_DEBUG", False)
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY")
if not SECRET_KEY:
    settings_module = os.environ.get("DJANGO_SETTINGS_MODULE", "")
    if settings_module.endswith((".development", ".test")):
        SECRET_KEY = "insecure-local-development-secret-key"
    else:
        raise ImproperlyConfigured("DJANGO_SECRET_KEY must be set")

ALLOWED_HOSTS = _csv_env("ALLOWED_HOSTS")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "corsheaders",
    # Rest Framework
    "rest_framework",
    "rest_framework_simplejwt",
    # Apps
    "interface.identity",
    "interface.events",
    "interface.vendors",
    "interface.documents.apps.DocumentsConfig",
    "interface.governance.apps.GovernanceConfig",
    # Infrastructure persistence (owns Event-context ORM models)
    "infrastructure.events.apps.EventsConfig",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "interface.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "interface.wsgi.application"


# ---------------------------------------------------------------------------
# Internationalization & time zone
# ---------------------------------------------------------------------------
LANGUAGE_CODE = os.environ.get("LANGUAGE_CODE", "en-us")
TIME_ZONE = os.environ.get("TIME_ZONE", "UTC")
USE_I18N = True
USE_TZ = True


# ---------------------------------------------------------------------------
# Database
# ---------------------------------------------------------------------------
# Django-compatible URL schemes. FASTAPI_DATABASE_URL may use asyncpg schemes,
# which Django cannot consume; only Django-compatible URLs are accepted here.
DJANGO_DATABASE_SCHEMES = {
    "cockroach",
    "mssql",
    "mssqlms",
    "mysql",
    "mysql-connector",
    "mysql2",
    "mysqlgis",
    "oracle",
    "oraclegis",
    "pgsql",
    "postgis",
    "postgres",
    "postgresql",
    "redshift",
    "spatialite",
    "sqlite",
    "timescale",
    "timescalegis",
}


def _mask_database_url(database_url: str) -> str:
    parsed = urlparse(database_url)
    if not parsed.netloc:
        return database_url
    host = parsed.hostname or ""
    port = f":{parsed.port}" if parsed.port else ""
    user = f"{parsed.username}:***@" if parsed.username else ""
    return parsed._replace(netloc=f"{user}{host}{port}").geturl()


def _django_database_url() -> str:
    explicit = os.getenv("DJANGO_DATABASE_URL")
    if explicit:
        return explicit
    fallback = os.getenv("DATABASE_URL")
    if not fallback:
        return f"sqlite:///{BASE_DIR / 'db.sqlite3'}"
    scheme = urlparse(fallback).scheme
    if scheme not in DJANGO_DATABASE_SCHEMES:
        masked = _mask_database_url(fallback)
        raise ImproperlyConfigured(
            "DATABASE_URL is not compatible with Django. Set DJANGO_DATABASE_URL "
            f"for Django and FASTAPI_DATABASE_URL for FastAPI. Received {masked!r}."
        )
    return fallback


DATABASES = {"default": dj_database_url.parse(_django_database_url())}

# Optional mutual-TLS for managed PostgreSQL (e.g. CockroachDB cloud).
# Defaults mirror the original hardcoded deployment paths.
if _env_bool("DATABASE_SSL", False):
    DATABASES["default"]["OPTIONS"]["sslmode"] = os.environ.get(
        "DATABASE_SSL_MODE", "verify-full"
    )
    DATABASES["default"]["OPTIONS"]["sslcert"] = os.environ.get(
        "DATABASE_SSL_CERT", "/etc/ssl/certs/client-cert.pem"
    )
    DATABASES["default"]["OPTIONS"]["sslkey"] = os.environ.get(
        "DATABASE_SSL_KEY", "/etc/ssl/private/client-key.pem"
    )
    DATABASES["default"]["OPTIONS"]["sslrootcert"] = os.environ.get(
        "DATABASE_SSL_ROOTCERT", "/etc/ssl/certs/ca.pem"
    )


# ---------------------------------------------------------------------------
# Authentication & passwords
# ---------------------------------------------------------------------------
AUTH_USER_MODEL = "identity.User"

# Length-first, OWASP-aligned: 12+ characters, no composition rules, no
# arbitrary rotation. Breached-password blocking and email-similarity checks
# are enforced by the domain PasswordPolicy (which also runs in the use
# cases), so the Django-side validators only mirror the length floor.
AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 12},
    },
]


# ---------------------------------------------------------------------------
# Event planning defaults
# ---------------------------------------------------------------------------
DEFAULT_EVENT_COUNTRY = os.environ.get("DEFAULT_EVENT_COUNTRY", "Rwanda")
WORKSPACE_PAGE_SIZE_DEFAULT = _positive_int_env("WORKSPACE_PAGE_SIZE_DEFAULT", "50")
WORKSPACE_PAGE_SIZE_MIN = _positive_int_env("WORKSPACE_PAGE_SIZE_MIN", "1")
WORKSPACE_PAGE_SIZE_MAX = _positive_int_env("WORKSPACE_PAGE_SIZE_MAX", "100")
DEFAULT_CURRENCY = os.environ.get("DEFAULT_CURRENCY", "RWF")


# ---------------------------------------------------------------------------
# Static & media
# ---------------------------------------------------------------------------
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "static"
MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"


# ---------------------------------------------------------------------------
# Document verification & media integrations
# ---------------------------------------------------------------------------
VENDOR_PORTFOLIO_MAX_UPLOAD_SIZE = int(
    os.environ.get("VENDOR_PORTFOLIO_MAX_UPLOAD_SIZE", "4194304")
)
VENDOR_PORTFOLIO_MIN_IMAGE_WIDTH = int(
    os.environ.get("VENDOR_PORTFOLIO_MIN_IMAGE_WIDTH", "800")
)
VENDOR_PORTFOLIO_MIN_IMAGE_HEIGHT = int(
    os.environ.get("VENDOR_PORTFOLIO_MIN_IMAGE_HEIGHT", "600")
)
VENDOR_VERIFICATION_DOCUMENT_MAX_SIZE_MB = int(
    os.environ.get("VENDOR_VERIFICATION_DOCUMENT_MAX_SIZE_MB", "5")
)

# Optional ODCR/OCR document verification preflight
ODCR_ENABLED = _env_bool("ODCR_ENABLED", False)
ODCR_API_URL = os.environ.get("ODCR_API_URL", "")
ODCR_API_KEY = os.environ.get("ODCR_API_KEY", "")
ODCR_TIMEOUT_SECONDS = _positive_int_env("ODCR_TIMEOUT_SECONDS", "10")

# Optional professional media analyzer
MEDIA_ANALYZER_ENABLED = _env_bool("MEDIA_ANALYZER_ENABLED", False)
MEDIA_ANALYZER_API_URL = os.environ.get("MEDIA_ANALYZER_API_URL", "")
MEDIA_ANALYZER_API_KEY = os.environ.get("MEDIA_ANALYZER_API_KEY", "")
MEDIA_ANALYZER_TIMEOUT_SECONDS = _positive_int_env(
    "MEDIA_ANALYZER_TIMEOUT_SECONDS", "10"
)


# ---------------------------------------------------------------------------
# REST framework & API throttling
# ---------------------------------------------------------------------------
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "infrastructure.identity.hardened_jwt_authentication.HardenedJWTAuthentication",
    ),
    "DEFAULT_PERMISSION_CLASSES": ("rest_framework.permissions.IsAuthenticated",),
    "EXCEPTION_HANDLER": "interface.common.exception_handler.api_exception_handler",
    "DEFAULT_THROTTLE_RATES": {
        "forgot_password_ip": os.environ.get("FORGOT_PASSWORD_IP_RATE", "5/min"),
        "forgot_password_email": os.environ.get("FORGOT_PASSWORD_EMAIL_RATE", "3/hour"),
        "reset_password_ip": os.environ.get("RESET_PASSWORD_IP_RATE", "10/min"),
        "reset_password_token": os.environ.get("RESET_PASSWORD_TOKEN_RATE", "5/hour"),
        "login_ip": os.environ.get("LOGIN_IP_RATE", "10/min"),
        "login_email": os.environ.get("LOGIN_EMAIL_RATE", "5/min"),
        "register_ip": os.environ.get("REGISTER_IP_RATE", "5/hour"),
        "register_email_domain": os.environ.get(
            "REGISTER_EMAIL_DOMAIN_RATE", "20/hour"
        ),
        "two_factor_ip": os.environ.get("TWO_FACTOR_IP_RATE", "10/min"),
        "two_factor_temp_token": os.environ.get("TWO_FACTOR_TEMP_TOKEN_RATE", "5/min"),
        "two_factor_enrollment": os.environ.get("TWO_FACTOR_ENROLLMENT_RATE", "5/min"),
        "email_verification_ip": os.environ.get("EMAIL_VERIFICATION_IP_RATE", "5/min"),
        "email_verification_email": os.environ.get(
            "EMAIL_VERIFICATION_EMAIL_RATE", "3/hour"
        ),
        "google_oauth_ip": os.environ.get("GOOGLE_OAUTH_IP_RATE", "20/min"),
        "public_vendor_inquiry": os.environ.get("PUBLIC_VENDOR_INQUIRY_RATE", "5/hour"),
        "event_create": os.environ.get("EVENT_CREATE_RATE", "10/hour"),
    },
}


# ---------------------------------------------------------------------------
# Abuse protection & account lockout
# ---------------------------------------------------------------------------
RATE_LIMIT_HASH_KEY = os.environ.get("RATE_LIMIT_HASH_KEY", "")
MFA_REPLAY_HMAC_KEY = os.environ.get("MFA_REPLAY_HMAC_KEY", "").strip()
COLLABORATION_INVITATION_HASH_KEY = os.environ.get(
    "COLLABORATION_INVITATION_HASH_KEY", ""
).strip()

LOGIN_FAILURE_LOCKOUT_THRESHOLD = _positive_int_env(
    "LOGIN_FAILURE_LOCKOUT_THRESHOLD", "8"
)
LOGIN_FAILURE_OBSERVATION_WINDOW_SECONDS = _positive_int_env(
    "LOGIN_FAILURE_OBSERVATION_WINDOW_SECONDS", "900"
)
LOGIN_FAILURE_LOCKOUT_SECONDS = _positive_int_env(
    "LOGIN_FAILURE_LOCKOUT_SECONDS", "900"
)
MFA_FAILURE_LOCKOUT_THRESHOLD = _positive_int_env("MFA_FAILURE_LOCKOUT_THRESHOLD", "5")
MFA_FAILURE_LOCKOUT_SECONDS = _positive_int_env("MFA_FAILURE_LOCKOUT_SECONDS", "900")
PASSWORD_RECOVERY_TRUST_X_FORWARDED_FOR = _env_bool(
    "PASSWORD_RECOVERY_TRUST_X_FORWARDED_FOR", False
)

# HttpOnly challenge cookies (seconds). These must match the temp-token /
# pending-link grant expiry so the client and server agree on the deadline.
MFA_TEMP_TOKEN_COOKIE_MAX_AGE = _positive_int_env(
    "MFA_TEMP_TOKEN_COOKIE_MAX_AGE", "180"
)
PENDING_OAUTH_LINK_COOKIE_MAX_AGE = _positive_int_env(
    "PENDING_OAUTH_LINK_COOKIE_MAX_AGE", "600"
)


# ---------------------------------------------------------------------------
# JSON web tokens & session security
# ---------------------------------------------------------------------------
JWT_ACCESS_TOKEN_LIFETIME_MINUTES = _positive_int_env(
    "JWT_ACCESS_TOKEN_LIFETIME_MINUTES", "15"
)
JWT_REFRESH_TOKEN_LIFETIME_DAYS = _positive_int_env(
    "JWT_REFRESH_TOKEN_LIFETIME_DAYS", "7"
)

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=JWT_ACCESS_TOKEN_LIFETIME_MINUTES),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=JWT_REFRESH_TOKEN_LIFETIME_DAYS),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "UPDATE_LAST_LOGIN": True,
    "ALGORITHM": "HS256",
    "AUDIENCE": os.environ.get("JWT_AUDIENCE") or None,
    "ISSUER": os.environ.get("JWT_ISSUER") or None,
    "SIGNING_KEY": SECRET_KEY,
    "JTI_CLAIM": "jti",
    "AUTH_HEADER_TYPES": ("Bearer",),
}


def _default_token_env() -> str:
    settings_module = os.environ.get("DJANGO_SETTINGS_MODULE", "").lower()
    if settings_module.endswith(".test"):
        return "test"
    if settings_module.endswith(".development"):
        return "development"
    return "development" if DEBUG else "production"


TOKEN_ENV = os.environ.get(
    "TOKEN_ENV",
    os.environ.get("APP_ENV", os.environ.get("DJANGO_ENV", _default_token_env())),
)


# ---------------------------------------------------------------------------
# Password recovery & email verification
# ---------------------------------------------------------------------------
PASSWORD_RESET_TIMEOUT = timedelta(
    hours=_positive_int_env("PASSWORD_RESET_TIMEOUT_HOURS", "1")
)
EMAIL_VERIFICATION_TIMEOUT = timedelta(
    days=_positive_int_env("EMAIL_VERIFICATION_TIMEOUT_DAYS", "3")
)
PASSWORD_RESET_HASH_KEY = os.environ.get("PASSWORD_RESET_HASH_KEY", "").strip()
EMAIL_VERIFICATION_CODE_HASH_KEY = os.environ.get(
    "EMAIL_VERIFICATION_CODE_HASH_KEY", ""
).strip()


# ---------------------------------------------------------------------------
# Celery & Redis
# ---------------------------------------------------------------------------
REDIS_URL = get_redis_url()
CELERY_BROKER_URL = os.getenv("CELERY_BROKER_URL", "")
CELERY_RESULT_BACKEND = os.getenv("CELERY_RESULT_BACKEND", "")
MARKETPLACE_PROJECTION_OUTBOX_RETRY_BATCH_SIZE = _positive_int_env(
    "MARKETPLACE_PROJECTION_OUTBOX_RETRY_BATCH_SIZE", "25"
)

if redis_uses_tls(REDIS_URL):
    CELERY_BROKER_USE_SSL = redis_ssl_options(REDIS_URL)
    CELERY_REDIS_BACKEND_USE_SSL = redis_ssl_options(REDIS_URL)


def _configure_celery_redis(redis_url: str) -> None:
    """Point the Celery broker/result backend at a Redis URL (with TLS options).

    Environment modules that override REDIS_URL reuse this so the broker,
    result backend, and TLS flags always stay consistent with the final URL.
    """
    globals().pop("CELERY_BROKER_USE_SSL", None)
    globals().pop("CELERY_REDIS_BACKEND_USE_SSL", None)
    globals()["CELERY_BROKER_URL"] = redis_url
    globals()["CELERY_RESULT_BACKEND"] = redis_url
    if redis_uses_tls(redis_url):
        globals()["CELERY_BROKER_USE_SSL"] = redis_ssl_options(redis_url)
        globals()["CELERY_REDIS_BACKEND_USE_SSL"] = redis_ssl_options(redis_url)


CELERY_BEAT_MARKETPLACE_RETRY_INTERVAL_MINUTES = _positive_int_env(
    "CELERY_BEAT_MARKETPLACE_RETRY_INTERVAL_MINUTES", "5"
)
CELERY_BEAT_MARKETPLACE_RECONCILE_HOUR = _non_negative_int_env(
    "CELERY_BEAT_MARKETPLACE_RECONCILE_HOUR", "3"
)
CELERY_BEAT_VERIFICATION_REMINDER_INTERVAL_MINUTES = _positive_int_env(
    "CELERY_BEAT_VERIFICATION_REMINDER_INTERVAL_MINUTES", "60"
)

# Safety-net email reminders for accounts that registered but never verified.
# VERIFICATION_EMAIL_GRACE_MINUTES skips accounts that registered so recently
# that the registration-time email may still be in flight, and
# VERIFICATION_EMAIL_NUDGE_COOLDOWN_HOURS bounds how often the reminder task
# may email the same address again.
VERIFICATION_EMAIL_GRACE_MINUTES = _positive_int_env(
    "VERIFICATION_EMAIL_GRACE_MINUTES", "30"
)
VERIFICATION_EMAIL_NUDGE_COOLDOWN_HOURS = _positive_int_env(
    "VERIFICATION_EMAIL_NUDGE_COOLDOWN_HOURS", "24"
)

CELERY_BEAT_SCHEDULE = {
    "retry-marketplace-projection-outbox": {
        "task": "tasks.marketplace_sync.retry_due_marketplace_projection_outbox_events_task",
        "schedule": crontab(
            minute=f"*/{CELERY_BEAT_MARKETPLACE_RETRY_INTERVAL_MINUTES}"
        ),
    },
    "reconcile-marketplace-projection": {
        "task": "tasks.marketplace_sync.reconcile_marketplace_projection_task",
        "schedule": crontab(hour=CELERY_BEAT_MARKETPLACE_RECONCILE_HOUR, minute=0),
    },
    "send-missed-verification-emails": {
        "task": "tasks.verification_tasks.send_missed_verification_emails_task",
        "schedule": crontab(
            minute=f"*/{CELERY_BEAT_VERIFICATION_REMINDER_INTERVAL_MINUTES}"
        ),
    },
    "archive-old-activity-logs": {
        "task": "tasks.activity_log_cleanup.archive_old_activity_logs",
        "schedule": crontab(hour=3, minute=0),  # Daily at 3 AM
    },
    "delete-old-archived-logs": {
        "task": "tasks.activity_log_cleanup.delete_old_archived_logs",
        "schedule": crontab(hour=4, minute=0, day_of_week=0),  # Weekly Sunday 4 AM
    },
    "retry-event-domain-events-outbox": {
        "task": "tasks.event_domain_events.retry_due_event_domain_events_task",
        "schedule": crontab(minute="*/2"),  # Every 2 minutes
    },
    "complete-due-events": {
        "task": "tasks.event_auto_complete.complete_due_events_task",
        "schedule": crontab(minute="*/5"),  # Every 5 minutes
    },
    # ── Checklist schedules ─────────────────────────────────────
    "detect-overdue-checklists": {
        "task": "tasks.checklist_overdue.detect_overdue_checklists",
        "schedule": crontab(minute="*/5"),  # Every 5 minutes
    },
    "schedule-checklist-reminders": {
        "task": "tasks.checklist_reminders.schedule_checklist_reminders",
        "schedule": crontab(minute="0", hour="*/2"),  # Every 2 hours
    },
}


# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
LOG_LEVEL = os.environ.get("LOG_LEVEL", "INFO").upper()

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "json": {
            "()": structlog.stdlib.ProcessorFormatter,
            "processor": structlog.processors.JSONRenderer(),
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "json",
        },
    },
    "root": {
        "handlers": ["console"],
        "level": LOG_LEVEL,
    },
}


# ---------------------------------------------------------------------------
# CORS & CSRF
# ---------------------------------------------------------------------------
CORS_ALLOW_ALL_ORIGINS = _env_bool("CORS_ALLOW_ALL_ORIGINS", False)
CORS_ALLOW_CREDENTIALS = True
CORS_ALLOWED_ORIGINS = _csv_env("CORS_ALLOWED_ORIGINS")
CSRF_TRUSTED_ORIGINS = _csv_env("CSRF_TRUSTED_ORIGINS")


# ---------------------------------------------------------------------------
# Email (SendGrid / SMTP)
# ---------------------------------------------------------------------------
SENDGRID_API_KEY = os.environ.get("SENDGRID_API_KEY", "")
DEFAULT_FROM_EMAIL = os.environ.get("DEFAULT_FROM_EMAIL", "no-reply@linkapro.local")
SERVER_EMAIL = os.environ.get("SERVER_EMAIL", DEFAULT_FROM_EMAIL)
EMAIL_BACKEND = os.environ.get(
    "EMAIL_BACKEND",
    "django.core.mail.backends.console.EmailBackend",
)
EMAIL_HOST = os.environ.get("EMAIL_HOST", "")
EMAIL_PORT = int(os.environ.get("EMAIL_PORT", "587"))
EMAIL_USE_TLS = _env_bool("EMAIL_USE_TLS", True)
EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD", SENDGRID_API_KEY)


# ---------------------------------------------------------------------------
# External integrations
# ---------------------------------------------------------------------------
# Cloudinary media storage
CLOUDINARY_CLOUD_NAME = os.environ.get("CLOUDINARY_CLOUD_NAME", "")
CLOUDINARY_API_KEY = os.environ.get("CLOUDINARY_API_KEY", "")
CLOUDINARY_API_SECRET = os.environ.get("CLOUDINARY_API_SECRET", "")

# Google OAuth
GOOGLE_CLIENT_ID = os.environ.get("GOOGLE_CLIENT_ID", "")
GOOGLE_CLIENT_SECRET = os.environ.get("GOOGLE_CLIENT_SECRET", "")
GOOGLE_REDIRECT_URI = os.environ.get("GOOGLE_REDIRECT_URI", "")
FRONTEND_URL = os.environ.get("FRONTEND_URL")

# reCAPTCHA
RECAPTCHA_SITE_KEY = os.environ.get("RECAPTCHA_SITE_KEY", "")
RECAPTCHA_SECRET_KEY = os.environ.get("RECAPTCHA_SECRET_KEY", "")

# FastAPI internal URL (for Celery tasks)
FASTAPI_INTERNAL_URL = os.environ.get("FASTAPI_INTERNAL_URL")
FASTAPI_INTERNAL_SHARED_SECRET = os.environ.get("FASTAPI_INTERNAL_SHARED_SECRET")

# HashiCorp Vault (production field encryption; file-mounted secrets preferred)
VAULT_ADDR = os.environ.get("VAULT_ADDR")
VAULT_ROLE_ID = os.environ.get("VAULT_ROLE_ID", "")
VAULT_ROLE_ID_FILE = os.environ.get("VAULT_ROLE_ID_FILE", "")
VAULT_SECRET_ID = os.environ.get("VAULT_SECRET_ID", "")
VAULT_SECRET_ID_FILE = os.environ.get("VAULT_SECRET_ID_FILE", "")
VAULT_TRANSIT_KEY_NAME = os.environ.get(
    "VAULT_TRANSIT_KEY_NAME", "linkapro-encryption-kek"
)
VAULT_AUTH_TIMEOUT_SECONDS = _positive_int_env("VAULT_AUTH_TIMEOUT_SECONDS", "10")
VAULT_REQUEST_TIMEOUT_SECONDS = _positive_int_env("VAULT_REQUEST_TIMEOUT_SECONDS", "15")
VAULT_TOKEN_RENEWAL_MARGIN_SECONDS = _non_negative_int_env(
    "VAULT_TOKEN_RENEWAL_MARGIN_SECONDS", "60"
)

# GitGuard Action
GITGUARDIAN_API_KEY = os.environ.get("GITGUARDIAN_API_KEY", "")
