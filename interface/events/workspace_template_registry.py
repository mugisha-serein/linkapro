"""Central registry that maps ``(event_type, country)`` pairs to template
generator callables.

A *template generator* is any callable with the signature::

    def generator(event: Event) -> EventTemplate | None:
        ...

It receives the event being created and must return an ``EventTemplate``
(or ``None`` if no specialised template is available).  When a generator
returns ``None`` the workspace service falls back to the generic DB
lookup that already exists today.

Usage::

    from interface.events.workspace_template_registry import registry

    # Register a generator for a new (event_type, country) combo
    registry.register("wedding", "Rwanda", ensure_rwanda_wedding_template)

    # Look up the right generator at runtime
    generator = registry.get("wedding", "Rwanda")
    if generator:
        template = generator(event)
"""

from __future__ import annotations

from collections.abc import Callable

from interface.events.models import Event, EventTemplate

# Type alias for a template generator callable.
TemplateGenerator = Callable[[Event], EventTemplate | None]


class WorkspaceTemplateRegistry:
    """Map ``(event_type, country)`` → template generator callable.

    ``country`` is stored in a case-insensitive manner so callers can
    register ``"Rwanda"`` and look up ``"rwanda"`` (or vice-versa) and
    still get a hit.
    """

    def __init__(self) -> None:
        self._generators: dict[tuple[str, str], TemplateGenerator] = {}

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def register(
        self,
        event_type: str,
        country: str,
        generator: TemplateGenerator,
    ) -> None:
        """Register *generator* for the given ``(event_type, country)`` pair.

        Overwrites any previous generator registered for the same key.
        """
        self._generators[(event_type, country.lower())] = generator

    def get(
        self,
        event_type: str,
        country: str,
    ) -> TemplateGenerator | None:
        """Return the registered generator for *event_type* / *country*, or
        ``None`` if no specialised generator exists."""
        return self._generators.get((event_type, country.lower()))

    def has_generator(self, event_type: str, country: str) -> bool:
        """Return ``True`` if a generator is registered for the pair."""
        return (event_type, country.lower()) in self._generators

    @property
    def registered_keys(self) -> list[tuple[str, str]]:
        """Return all registered ``(event_type, country)`` keys (for testing
        and introspection)."""
        return list(self._generators.keys())


# Module-level singleton — import this wherever you need the registry.
registry = WorkspaceTemplateRegistry()
