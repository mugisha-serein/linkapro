from application.documents.handlers import (
    DocumentCommandHandlers,
    DocumentQueryHandlers,
)
from infrastructure.events.dispatcher import EventDispatcher
from infrastructure.repos.django_export_job_repository import (
    DjangoExportJobRepository,
)


def get_command_handlers():
    return DocumentCommandHandlers(
        job_repo=DjangoExportJobRepository(),
        event_dispatcher=EventDispatcher(),
    )


def get_query_handlers():
    return DocumentQueryHandlers(
        job_repo=DjangoExportJobRepository(),
    )
