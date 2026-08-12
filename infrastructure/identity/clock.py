"""System clock implementation for identity application ports."""

from datetime import UTC, datetime

from application.identity.shared.ports.clock import Clock


class SystemClock(Clock):
    def now(self) -> datetime:
        return datetime.now(UTC)


__all__ = ["SystemClock"]
