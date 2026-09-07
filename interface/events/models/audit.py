"""Audit model re-exports — backward-compatibility shim.

All model definitions live in ``infrastructure.events.models``.
"""

from infrastructure.events.models import (  # noqa: F401
    EventActivityLog,
    EventDomainEventOutbox,
    NotificationPreference,
)
