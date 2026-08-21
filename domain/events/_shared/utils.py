"""Shared utility functions for the event domain layer."""

from datetime import UTC, datetime


def utc_now() -> datetime:
    """Return the current UTC time with timezone info."""
    return datetime.now(UTC)
