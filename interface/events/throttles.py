"""Throttles for the event planning module."""

from rest_framework.throttling import ScopedRateThrottle


class EventCreateThrottle(ScopedRateThrottle):
    """Rate-limit event creation per authenticated planner.

    Uses the ``user`` scope so each planner has an independent counter.
    """

    scope = "event_create"
