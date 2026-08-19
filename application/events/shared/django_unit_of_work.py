"""Django transaction-backed Unit of Work for event planning flows."""

from __future__ import annotations

from typing import Self

from django.db import transaction


class DjangoEventUnitOfWork:
    """Wraps ``transaction.atomic`` as a Unit of Work.

    Usage::

        with DjangoEventUnitOfWork() as uow:
            # ... multiple repository writes ...
            uow.commit()

    If an exception propagates out of the ``with`` block the underlying
    savepoint is rolled back automatically.  Calling :meth:`commit`
    explicitly marks the successful end of the unit; calling
    :meth:`rollback` aborts early without re-raising.
    """

    def __init__(self) -> None:
        self._committed = False

    def __enter__(self) -> Self:
        self._exit_stack = transaction.atomic()
        self._token = self._exit_stack.__enter__()
        return self

    def __exit__(self, exc_type, exc, traceback) -> bool | None:
        if exc_type is not None:
            # Exception path — let the atomic block roll back the savepoint.
            self._exit_stack.__exit__(exc_type, exc, traceback)
            return None  # do not suppress the exception

        if not self._committed:
            # No explicit commit and no exception — roll back so callers
            # must call commit() deliberately.
            self._exit_stack.__exit__(None, None, None)
            return None

        self._exit_stack.__exit__(None, None, None)
        return None

    def commit(self) -> None:
        """Mark the unit of work as successfully completed."""
        self._committed = True

    def rollback(self) -> None:
        """Explicitly roll back without raising."""
        self._committed = False
        self._exit_stack.__exit__(ValueError, ValueError("rollback"), None)
