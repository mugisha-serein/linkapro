"""Shared utility functions for the event domain layer."""

from datetime import datetime, timezone


def utc_now() -> datetime:
    """Return the current UTC time with timezone info."""
    return datetime.now(timezone.utc)
