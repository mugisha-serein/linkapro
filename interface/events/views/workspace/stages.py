"""Workspace stage views — stage detail and patch operations."""

from rest_framework import status
from rest_framework.response import Response

from ...workspace_serializers import EventStageSerializer
from ...workspace_service import log_workspace_activity
from ..base import PlannerWorkspaceView


class EventStageDetailView(PlannerWorkspaceView):
    def patch(self, request, event_id, stage_id):
        event = self.get_event(request, event_id)
        if not event:
            return self.not_found()

        from application.events.workspace.commands import UpdateStageCommand
        from interface.events.services import get_workspace_command_handlers

        data = {k: v for k, v in request.data.items() if k != "version"}
        client_version = request.data.get("version")

        cmd = UpdateStageCommand(
            event_id=event.id,
            actor_id=request.user.id,
            stage_id=stage_id,
            data=data,
            expected_version=client_version,
        )
        handler = get_workspace_command_handlers()
        try:
            dto = handler.update_stage(cmd)
        except Exception as exc:
            error_msg = str(exc)
            if "Conflict" in error_msg or "conflict" in error_msg.lower():
                return Response(
                    {
                        "error": "Conflict",
                        "detail": "The record has been modified since you loaded it. Please refresh and try again.",
                    },
                    status=status.HTTP_409_CONFLICT,
                )
            if "not found" in error_msg.lower():
                return self.not_found()
            return Response({"error": error_msg}, status=status.HTTP_400_BAD_REQUEST)

        # Re-fetch the ORM model for DRF serialization.
        from ...models import EventStage
        instance = EventStage.objects.filter(
            id=stage_id, event_id=event.id
        ).first()
        if instance is None:
            # Fallback: serialize from DTO if ORM model not found.
            return Response({
                "id": str(dto.id),
                "event_id": str(dto.event_id),
                "name": dto.name,
                "slug": "",
                "description": dto.description,
                "status": dto.status,
                "order": dto.order,
                "version": dto.version,
            })

        log_workspace_activity(
            event, request.user, "stage_updated", instance, {"status": dto.status}
        )
        return Response(EventStageSerializer(instance).data)
