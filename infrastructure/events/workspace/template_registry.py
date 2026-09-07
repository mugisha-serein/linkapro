"""Infrastructure workspace template registry.

Maps ``(event_type, country)`` pairs to generator callables.  This is the
ONE authoritative template registry — the Interface registry was removed
in Increment 19.
"""
from __future__ import annotations

from collections.abc import Callable

TemplateGenerator = Callable[..., object]


class _WorkspaceTemplateRegistry:
    """Map ``(event_type, country)`` → template generator callable."""

    def __init__(self) -> None:
        self._generators: dict[tuple[str, str], TemplateGenerator] = {}

    def register(
        self, event_type: str, country: str, generator: TemplateGenerator,
    ) -> None:
        self._generators[(event_type, country.lower())] = generator

    def get(self, event_type: str, country: str) -> TemplateGenerator | None:
        return self._generators.get((event_type, country.lower()))

    def has_generator(self, event_type: str, country: str) -> bool:
        return (event_type, country.lower()) in self._generators


# Module-level singleton — the ONE authoritative registry.
_registry = _WorkspaceTemplateRegistry()


def register_template_generator(
    event_type: str, country: str, generator: TemplateGenerator,
) -> None:
    """Public helper so Interface can register generators at startup."""
    _registry.register(event_type, country, generator)


def get_registry() -> _WorkspaceTemplateRegistry:
    """Return the singleton registry for internal use."""
    return _registry
