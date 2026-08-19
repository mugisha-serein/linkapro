"""Unit-of-work port for event planning multi-write flows."""

from __future__ import annotations

from typing import Protocol, Self


class EventUnitOfWork(Protocol):
    """Transaction boundary for event-planning application flows.

    Wraps a Django ``transaction.atomic`` savepoint so that callers can
    group multiple repository writes (event + workspace + activity log)
    into a single atomic unit.  On exception the savepoint is rolled
    back automatically; callers may also call :meth:`commit` explicitly
    at the end of the happy path.
    """

    def __enter__(self) -> Self: ...

    def __exit__(self, exc_type, exc, traceback) -> bool | None: ...

    def commit(self) -> None: ...

    def rollback(self) -> None: ...
