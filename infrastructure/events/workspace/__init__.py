"""Infrastructure workspace package.

Re-exports the public symbols that were previously available from
``infrastructure.events.workspace_generator`` for backward compatibility.
"""
from .generator import DjangoWorkspaceGenerator
from .template_registry import (
    TemplateGenerator,
    register_template_generator,
)
from .materializer import safe_subtract_days

__all__ = [
    "DjangoWorkspaceGenerator",
    "TemplateGenerator",
    "register_template_generator",
    "safe_subtract_days",
]
