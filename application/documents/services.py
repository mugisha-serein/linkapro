"""Application services factory — dependency injection boundary.

This module creates handler instances with their dependencies.
It depends ONLY on ports (abstract interfaces), never on concrete
Infrastructure implementations.

The Interface layer is responsible for providing concrete implementations
of the ports when constructing these handlers.
"""

from __future__ import annotations

from .handlers import DocumentCommandHandlers, DocumentQueryHandlers


def get_export_command_handlers(
    job_repo, event_dispatcher
) -> DocumentCommandHandlers:
    """Create DocumentCommandHandlers with injected dependencies.

    Args:
        job_repo: An IExportJobRepository implementation.
        event_dispatcher: An event dispatcher implementing dispatch().
    """
    return DocumentCommandHandlers(job_repo=job_repo, event_dispatcher=event_dispatcher)


def get_export_query_handlers(job_repo) -> DocumentQueryHandlers:
    """Create DocumentQueryHandlers with injected dependencies.

    Args:
        job_repo: An IExportJobRepository implementation.
    """
    return DocumentQueryHandlers(job_repo=job_repo)
