"""Pending OAuth link persistence port."""

from __future__ import annotations

from typing import Any, Protocol


class PendingOAuthLinkStore(Protocol):
    """One-shot store for deferred Google auto-links keyed by a random grant."""

    def save(self, link: Any) -> None:
        ...

    def get(self, grant: str) -> Any | None:
        ...

    def take(self, grant: str) -> Any | None:
        """Atomically retrieve and remove a pending link for ``grant``.

        The grant is single-use by construction: concurrent callers race, and
        exactly one wins the value; every other caller receives ``None``.
        """
        ...

    def consume(self, grant: str) -> None:
        ...


__all__ = ["PendingOAuthLinkStore"]
