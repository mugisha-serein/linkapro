"""Workspace document export views."""

from rest_framework import status
from rest_framework.response import Response

from ..base import PlannerWorkspaceView


class EventDocumentExportView(PlannerWorkspaceView):
    """Trigger an async export (PDF / Excel) for an event."""

    def post(self, request, event_id):
        from interface.documents.models import ExportJob

        event = self.get_event(request, event_id)
        if not event:
            return self.not_found()

        export_type = request.data.get("export_type")
        if export_type not in dict(ExportJob.ExportType.choices):
            return Response(
                {
                    "export_type": [
                        f"Invalid choice. Must be one of: {', '.join(c[0] for c in ExportJob.ExportType.choices)}"
                    ]
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        from ...workspace_export_service import request_workspace_export

        job = request_workspace_export(
            event=event,
            export_type=export_type,
            user_id=request.user.id,
        )

        return Response(
            {
                "id": str(job.id),
                "export_type": job.export_type,
                "status": job.status,
                "message": "Export queued. Poll the status endpoint for completion.",
            },
            status=status.HTTP_202_ACCEPTED,
        )
