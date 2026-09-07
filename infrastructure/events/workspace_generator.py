"""Backward-compatible re-export from the workspace package.

This module previously contained the entire workspace generator implementation.
It has been refactored into a focused package:

    infrastructure/events/workspace/
        __init__.py               — re-exports
        template_registry.py      — template registry singleton
        template_resolver.py      — template resolution logic
        materializer.py           — workspace record materialization
        migration.py              — workspace migration logic
        generator.py              — DjangoWorkspaceGenerator class

All public symbols are re-exported here for backward compatibility.
"""
from .workspace import (  # noqa: F401
    DjangoWorkspaceGenerator,
    TemplateGenerator,
    register_template_generator,
    safe_subtract_days,
)

__all__ = [
    "DjangoWorkspaceGenerator",
    "TemplateGenerator",
    "register_template_generator",
    "safe_subtract_days",
]
