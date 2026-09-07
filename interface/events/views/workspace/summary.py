"""Workspace summary view — dashboard aggregation and event overview."""

from django.core.exceptions import ImproperlyConfigured
from django.db.models import Count, Q
from rest_framework import status
from rest_framework.response import Response

from interface.common.api_responses import api_error
from ...workspace_serializers import (
    EventStageSerializer,
    EventTaskSerializer,
)
from ...services import get_stage_repo
from ..base import PlannerWorkspaceView


class EventWorkspaceView(PlannerWorkspaceView):
    def get(self, request, event_id):
        event = self.get_event(request, event_id)
        if not event:
            return self.not_found()

        # Ensure workspace is generated if a template exists.
        from interface.events.services import get_generate_workspace_handler
        try:
            handler = get_generate_workspace_handler()
            handler.generate(event_id=event.id, actor_id=request.user.id)
        except ImproperlyConfigured as exc:
            return api_error(
                code="rwanda_wedding_template_missing",
                message="We could not prepare your wedding workspace. Please try again or contact support.",
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
                extra={"detail": str(exc)},
                request=request,
            )
        except Exception:
            pass

        # Route through Application/Infrastructure for aggregation.
        from interface.events.services.factories import (
            _get_workspace_summary_reader,
        )
        reader = _get_workspace_summary_reader()
        summary = reader.get_workspace_summary(event.id)
        if summary is None:
            return self.not_found()

        # Serialize stages using DRF serializer for backward compatibility.
        from ...models import EventStage, EventTask as EventTaskModel
        stages_qs = EventStage.objects.filter(
            event_id=event.id
        ).annotate(
            tasks_count=Count("tasks"),
            completed_tasks_count=Count(
                "tasks", filter=Q(tasks__status=EventTaskModel.Status.COMPLETED)
            ),
        ).order_by("order", "id")

        # Serialize upcoming tasks using DRF serializer.
        upcoming_qs = (
            EventTaskModel.objects.filter(
                event_id=event.id,
            )
            .exclude(status=EventTaskModel.Status.COMPLETED)
            .select_related("stage")[:8]
        )

        return Response(
            {
                "event": {
                    "id": str(summary.event_id),
                    "name": summary.event_name,
                    "event_type": summary.event_type,
                    "event_date": summary.event_date,
                    "venue": summary.venue,
                    "country": summary.country,
                    "expected_guests": summary.expected_guests,
                    "total_budget": summary.total_budget,
                },
                "progress_percent": summary.progress_percent,
                "task_summary": {
                    "total": summary.task_summary.total,
                    "completed": summary.task_summary.completed,
                },
                "budget_summary": {
                    "estimated": summary.budget_summary.estimated,
                    "actual": summary.budget_summary.actual,
                },
                "vendor_summary": {
                    "total": summary.vendor_summary.total,
                    "booked": summary.vendor_summary.booked,
                },
                "stages": EventStageSerializer(stages_qs, many=True).data,
                "upcoming_tasks": EventTaskSerializer(upcoming_qs, many=True).data,
                "recent_activity": [
                    {
                        "id": str(a.id),
                        "action": a.action,
                        "entity_type": a.entity_type,
                        "entity_id": str(a.entity_id) if a.entity_id else None,
                        "details": a.details,
                        "actor_name": a.actor_name,
                        "created_at": a.created_at,
                    }
                    for a in summary.recent_activity
                ],
            }
        )
