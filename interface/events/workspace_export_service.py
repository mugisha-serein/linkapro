"""Bridge between the event-planning workspace and the document export pipeline.

When a planner triggers an export from the workspace (event brief, budget
report, guest list, etc.), this module:

1. Creates an ``ExportJob`` via the application-layer command handlers.
2. Dispatches an ``ExportRequested`` domain event so the Celery worker
   picks up the job and generates the file.
3. On completion, an ``EventDocument`` record is automatically created
   linking the generated file back to the workspace.

All ORM writes go through Infrastructure — this module only orchestrates
Application use cases and Infrastructure ports.
"""

from __future__ import annotations

import logging

from django.db import transaction

from application.documents.commands import RequestExportCommand
from interface.documents.models import ExportJob
from interface.events.models import Event

logger = logging.getLogger(__name__)

# Human-readable titles for each export type.
_EXPORT_TITLES: dict[str, str] = {
    ExportJob.ExportType.EVENT_BRIEF: "Event Brief",
    ExportJob.ExportType.TIMELINE: "Timeline",
    ExportJob.ExportType.BUDGET: "Budget Report",
    ExportJob.ExportType.GUEST_LIST: "Guest List",
}

# Map export types to document_type values for EventDocument.
_EXPORT_DOC_TYPES: dict[str, str] = {
    ExportJob.ExportType.EVENT_BRIEF: "export_event_brief",
    ExportJob.ExportType.TIMELINE: "export_timeline",
    ExportJob.ExportType.BUDGET: "export_budget",
    ExportJob.ExportType.GUEST_LIST: "export_guest_list",
}


def _log_export_activity(
    *,
    event_id,
    actor_id,
    action: str,
    entity_type: str,
    entity_id,
    details: dict,
) -> None:
    """Log export activity through the ActivityLogPort."""
    from infrastructure.events.activity_logger import DjangoActivityLogger

    logger_inst = DjangoActivityLogger()
    logger_inst.log(
        event_id=event_id,
        actor_id=actor_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        details=details,
    )


def request_workspace_export(
    *,
    event: Event,
    export_type: str,
    user_id,
) -> ExportJob:
    """Create an export job for *event* and kick off the Celery worker.

    Returns the created ``ExportJob`` instance (still in PENDING state).
    The Celery task will mark it PROCESSING → COMPLETED and upload the
    file to Cloudinary.

    After completion the ``EventDocument`` record is created by
    :func:`link_export_to_document`.
    """
    from interface.documents.services import get_command_handlers

    handlers = get_command_handlers()
    cmd = RequestExportCommand(
        event_id=event.id,
        requested_by=user_id,
        export_type=export_type,
    )
    job_dto = handlers.request_export(cmd)

    # Fetch the model instance so callers can access all fields.
    job = ExportJob.objects.get(id=job_dto.id)

    # Log through ActivityLogPort — no direct ORM write.
    _log_export_activity(
        event_id=event.id,
        actor_id=user_id,
        action="export_requested",
        entity_type="export_job",
        entity_id=job.id,
        details={"export_type": export_type},
    )

    return job


def link_export_to_document(job_id):
    """Create an ``EventDocument`` record for a completed export job.

    This is called after the Celery worker finishes generating the file.
    It can be invoked from a signal, a post-save hook, or a management
    command that reconciles completed exports.

    Returns the created ``EventDocument`` ID, or ``None`` if the job is
    not yet complete or already linked.
    """
    try:
        job = ExportJob.objects.select_related("event").get(id=job_id)
    except ExportJob.DoesNotExist:
        return None

    if job.status != ExportJob.Status.COMPLETED or not job.file_url:
        return None

    from infrastructure.events.models import EventDocument as InfraEventDocument

    # Avoid creating duplicate links.
    if InfraEventDocument.objects.filter(
        event_id=job.event_id,
        file_url=job.file_url,
    ).exists():
        return None

    title = _EXPORT_TITLES.get(job.export_type, job.export_type)
    doc_type = _EXPORT_DOC_TYPES.get(job.export_type, "export")

    with transaction.atomic():
        doc = InfraEventDocument.objects.create(
            event_id=job.event_id,
            title=title,
            document_type=doc_type,
            file_url=job.file_url,
            notes=f"Auto-generated from {job.get_export_type_display()} export.",
        )
        # Log through ActivityLogPort — no direct ORM write.
        _log_export_activity(
            event_id=job.event_id,
            actor_id=None,
            action="export_completed",
            entity_type="event_document",
            entity_id=doc.id,
            details={
                "export_type": job.export_type,
                "export_job_id": str(job.id),
            },
        )

    logger.info(
        "Linked export job %s to EventDocument %s for event %s",
        job.id,
        doc.id,
        job.event_id,
    )
    return doc
