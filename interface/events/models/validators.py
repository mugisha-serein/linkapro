"""Shared validators for event models.

All validator definitions live in ``infrastructure.events.models``.
This module re-exports them for backward compatibility.
"""

from infrastructure.events.models import (  # noqa: F401
    ALLOWED_URL_HOSTS,
    ALLOWED_URL_SCHEMES,
    validate_secure_url,
)
