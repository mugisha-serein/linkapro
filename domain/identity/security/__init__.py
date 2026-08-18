"""Security-event model — append-only audit records."""

from .security_event import (
    SecurityEvent,
    SecurityEventSeverity,
    SecurityEventType,
    severity_for,
)

__all__ = [
    "SecurityEvent",
    "SecurityEventSeverity",
    "SecurityEventType",
    "severity_for",
]
