"""Workspace views — stages, tasks, budget items, vendor requirements, questions, timeline, documents, activity, recommendations, export, upgrade."""

from decimal import Decimal

from django.core.exceptions import ImproperlyConfigured
from django.db import transaction
from django.db.models import Count, F, Q, Sum
from rest_framework import status
from rest_framework.response import Response

from domain.events.shared.utils import utc_now

from interface.common.api_responses import api_error
from interface.events.response_serializers import serialize_activity, serialize_vendor
from interface.vendors.models import ServicePackage, VendorProfile

from ..models import (
    EventActivityLog,
    EventBudgetItem,
    EventDocument,
    EventQuestionAnswer,
    EventTask,
    EventTimelineItem,
    EventVendorRequirement,
)
from ..services import get_stage_repo
from ..workspace_serializers import (
    EventBudgetItemSerializer,
    EventDocumentSerializer,
    EventQuestionAnswerSerializer,
    EventStageSerializer,
    EventTaskSerializer,
    EventTimelineItemSerializer,
    EventVendorRequirementSerializer,
)
from ..workspace_service import generate_event_workspace, log_workspace_activity
from ..workspace_template_registry import registry
from .base import PlannerWorkspaceView, paginated_response


def _stage_for_event(event, stage_id):
    return get_stage_repo().get_by_id(stage_id) if stage_id else None


# ---------------------------------------------------------------------------
# Workspace summary
# ---------------------------------------------------------------------------


class EventWorkspaceView(PlannerWorkspaceView):
    def get(self, request, event_id):
        event = self.get_event(request, event_id)
        if not event:
            return self.not_found()
        if registry.has_generator(event.event_type, event.country):
            try:
                generate_event_workspace(event)
            except ImproperlyConfigured as exc:
                return api_error(
                    code="rwanda_wedding_template_missing",
                    message="We could not prepare your wedding workspace. Please try again or contact support.",
                    status=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    extra={"detail": str(exc)},
                    request=request,
                )

        stages = event.workspace_stages.annotate(
            tasks_count=Count("tasks"),
            completed_tasks_count=Count(
                "tasks", filter=Q(tasks__status=EventTask.Status.COMPLETED)
            ),
        ).order_by("order", "id")
        budget = event.workspace_budget_items.aggregate(
            estimated=Sum("estimated_cost"), actual=Sum("actual_cost")
        )
        task_counts = event.workspace_tasks.aggregate(
            total=Count("id"),
            completed=Count("id", filter=Q(status=EventTask.Status.COMPLETED)),
        )
        total_tasks = task_counts["total"] or 0
        return Response(
            {
                "event": {
                    "id": str(event.id),
                    "name": event.name,
                    "event_type": event.event_type,
                    "event_date": event.event_date.isoformat(),
                    "venue": event.venue,
                    "country": event.country,
                    "expected_guests": event.expected_guests,
                    "total_budget": str(event.total_budget),
                },
                "progress_percent": round(
                    ((task_counts["completed"] or 0) / total_tasks) * 100, 1
                )
                if total_tasks
                else 0,
                "task_summary": {
                    "total": total_tasks,
                    "completed": task_counts["completed"] or 0,
                },
                "budget_summary": {
                    "estimated": str(budget["estimated"] or Decimal(0)),
                    "actual": str(budget["actual"] or Decimal(0)),
                },
                "vendor_summary": {
                    "total": event.workspace_vendor_requirements.count(),
                    "booked": event.workspace_vendor_requirements.filter(
                        status=EventVendorRequirement.Status.BOOKED
                    ).count(),
                },
                "stages": EventStageSerializer(stages, many=True).data,
                "upcoming_tasks": EventTaskSerializer(
                    event.workspace_tasks.exclude(
                        status=EventTask.Status.COMPLETED
                    ).select_related("stage")[:8],
                    many=True,
                ).data,
                "recent_activity": [
                    serialize_activity(item)
                    for item in event.workspace_activity.select_related("actor")[:10]
                ],
            }
        )


# ---------------------------------------------------------------------------
# Stage detail
# ---------------------------------------------------------------------------


class EventStageDetailView(PlannerWorkspaceView):
    def patch(self, request, event_id, stage_id):
        event = self.get_event(request, event_id)
        if not event:
            return self.not_found()

        stage_repo = get_stage_repo()
        stage = stage_repo.get_by_id(stage_id)
        if not stage or stage.event_id != event.id:
            return self.not_found()

        client_version = request.data.get("version")
        if client_version is not None and stage.version != client_version:
            return Response(
                {
                    "error": "Conflict",
                    "detail": "The record has been modified since you loaded it. Please refresh and try again.",
                },
                status=status.HTTP_409_CONFLICT,
            )

        data = {k: v for k, v in request.data.items() if k != "version"}
        if "name" in data:
            stage.name = data["name"]
        if "description" in data:
            stage.description = data["description"]
        if "status" in data:
            stage.transition_status(data["status"])
        if "order" in data:
            stage.order = data["order"]
        stage.version += 1
        stage.updated_at = utc_now()
        saved = stage_repo.save(stage)

        log_workspace_activity(
            event, request.user, "stage_updated", saved, {"status": saved.status.value}
        )
        return Response(EventStageSerializer(saved).data)


# ---------------------------------------------------------------------------
# Generic collection / detail views for workspace items
# ---------------------------------------------------------------------------


class WorkspaceCollectionView(PlannerWorkspaceView):
    model = None
    serializer_class = None

    def queryset(self, event):
        return self.model.objects.filter(
            event_id=event.id, event__planner_id=event.planner_id
        ).select_related("stage")

    def get(self, request, event_id):
        event = self.get_event(request, event_id)
        if not event:
            return self.not_found()
        queryset = self.queryset(event)
        stage_id = request.query_params.get("stage_id")
        status_value = request.query_params.get("status")
        if stage_id:
            queryset = queryset.filter(stage_id=stage_id)
        if status_value and any(
            field.name == "status" for field in self.model._meta.fields
        ):
            queryset = queryset.filter(status=status_value)
        return paginated_response(request, queryset, self.serializer_class)

    def post(self, request, event_id):
        event = self.get_event(request, event_id)
        if not event:
            return self.not_found()
        stage = (
            _stage_for_event(event, request.data.get("stage"))
            if request.data.get("stage")
            else None
        )
        if request.data.get("stage") and not stage:
            return Response({"stage": ["Stage not found for this event."]}, status=400)
        serializer = self.serializer_class(data=request.data)
        serializer.is_valid(raise_exception=True)
        instance = serializer.save(event=event)
        log_workspace_activity(
            event, request.user, f"{self.model._meta.model_name}_created", instance
        )
        return Response(
            self.serializer_class(instance).data, status=status.HTTP_201_CREATED
        )


class WorkspaceDetailView(PlannerWorkspaceView):
    model = None
    serializer_class = None

    def get_object(self, event, object_id):
        return (
            self.model.objects.filter(
                id=object_id, event_id=event.id, event__planner_id=event.planner_id
            )
            .select_related("stage")
            .first()
        )

    def patch(self, request, event_id, object_id):
        event = self.get_event(request, event_id)
        if not event:
            return self.not_found()

        client_version = request.data.get("version")

        if "stage" in request.data and not _stage_for_event(
            event, request.data["stage"]
        ):
            return Response({"stage": ["Stage not found for this event."]}, status=400)
        if (
            self.model is EventVendorRequirement
            and request.data.get("assigned_vendor")
            and not VendorProfile.objects.filter(
                id=request.data["assigned_vendor"], status=VendorProfile.Status.APPROVED
            ).exists()
        ):
            return Response(
                {"assigned_vendor": ["Choose an approved vendor."]}, status=400
            )

        data = {k: v for k, v in request.data.items() if k != "version"}

        with transaction.atomic():
            if client_version is not None:
                instance = (
                    self.model.objects.select_for_update()
                    .filter(
                        id=object_id,
                        event_id=event.id,
                        version=client_version,
                    )
                    .first()
                )
                if instance is None:
                    return Response(
                        {
                            "error": "Conflict",
                            "detail": "The record has been modified since you loaded it. Please refresh and try again.",
                        },
                        status=status.HTTP_409_CONFLICT,
                    )
            else:
                instance = self.get_object(event, object_id)
                if not instance:
                    return self.not_found()

            serializer = self.serializer_class(instance, data=data, partial=True)
            serializer.is_valid(raise_exception=True)
            serializer.save()

            self.model.objects.filter(id=instance.id).update(version=F("version") + 1)

        log_workspace_activity(
            event, request.user, f"{self.model._meta.model_name}_updated", instance
        )
        instance.refresh_from_db()
        return Response(self.serializer_class(instance).data)

    def delete(self, request, event_id, object_id):
        event = self.get_event(request, event_id)
        instance = self.get_object(event, object_id) if event else None
        if not instance:
            return self.not_found()
        model_name = self.model._meta.model_name
        entity_id = instance.id
        instance.delete()
        EventActivityLog.objects.create(
            event=event,
            actor=request.user,
            actor_email=request.user.email,
            action=f"{model_name}_deleted",
            entity_type=model_name,
            entity_id=entity_id,
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------------------
# Concrete workspace views
# ---------------------------------------------------------------------------


class EventTaskListView(WorkspaceCollectionView):
    model = EventTask
    serializer_class = EventTaskSerializer


class EventTaskDetailView(WorkspaceDetailView):
    model = EventTask
    serializer_class = EventTaskSerializer


class EventBudgetItemListView(WorkspaceCollectionView):
    model = EventBudgetItem
    serializer_class = EventBudgetItemSerializer


class EventBudgetItemDetailView(WorkspaceDetailView):
    model = EventBudgetItem
    serializer_class = EventBudgetItemSerializer


class EventVendorRequirementListView(WorkspaceCollectionView):
    model = EventVendorRequirement
    serializer_class = EventVendorRequirementSerializer

    def queryset(self, event):
        return super().queryset(event).select_related("assigned_vendor")


class EventVendorRequirementDetailView(WorkspaceDetailView):
    model = EventVendorRequirement
    serializer_class = EventVendorRequirementSerializer


class EventQuestionAnswerListView(PlannerWorkspaceView):
    def get(self, request, event_id):
        event = self.get_event(request, event_id)
        if not event:
            return self.not_found()
        queryset = EventQuestionAnswer.objects.filter(
            event_id=event.id, event__planner_id=request.user.id
        ).select_related("stage")
        if request.query_params.get("stage_id"):
            queryset = queryset.filter(stage_id=request.query_params["stage_id"])
        return paginated_response(request, queryset, EventQuestionAnswerSerializer)


class EventQuestionAnswerDetailView(WorkspaceDetailView):
    model = EventQuestionAnswer
    serializer_class = EventQuestionAnswerSerializer


class EventTimelineItemListView(WorkspaceCollectionView):
    model = EventTimelineItem
    serializer_class = EventTimelineItemSerializer


class EventTimelineItemDetailView(WorkspaceDetailView):
    model = EventTimelineItem
    serializer_class = EventTimelineItemSerializer


class EventDocumentListView(WorkspaceCollectionView):
    model = EventDocument
    serializer_class = EventDocumentSerializer


class EventDocumentDetailView(WorkspaceDetailView):
    model = EventDocument
    serializer_class = EventDocumentSerializer


# ---------------------------------------------------------------------------
# Document export
# ---------------------------------------------------------------------------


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

        from ..workspace_export_service import request_workspace_export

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


# ---------------------------------------------------------------------------
# Activity log
# ---------------------------------------------------------------------------


class EventActivityView(PlannerWorkspaceView):
    def get(self, request, event_id):
        event = self.get_event(request, event_id)
        if not event:
            return self.not_found()
        items = EventActivityLog.objects.filter(
            event_id=event.id, event__planner_id=request.user.id, is_archived=False
        ).select_related("actor")
        return Response(
            {
                "count": items.count(),
                "results": [serialize_activity(item) for item in items[:100]],
            }
        )


# ---------------------------------------------------------------------------
# Vendor recommendations
# ---------------------------------------------------------------------------


class EventVendorRecommendationView(PlannerWorkspaceView):
    def get(self, request, event_id):
        from ..vendor_recommendation_scoring import score_vendors

        event = self.get_event(request, event_id)
        if not event:
            return self.not_found()
        requirement = None
        if request.query_params.get("requirement_id"):
            requirement = EventVendorRequirement.objects.filter(
                id=request.query_params["requirement_id"],
                event_id=event.id,
                event__planner_id=request.user.id,
            ).first()
            if not requirement:
                return self.not_found()
        category = request.query_params.get("category") or (
            requirement.category if requirement else None
        )
        vendors = VendorProfile.objects.filter(status=VendorProfile.Status.APPROVED)
        if category:
            vendors = vendors.filter(category=category)
        location_filtered = vendors
        if event.venue:
            location = event.venue.split(",")[0].strip()
            location_filtered = vendors.filter(service_area__icontains=location)
        if requirement and requirement.maximum_budget is not None:
            budget_filtered = location_filtered.filter(
                packages__is_deleted=False,
                packages__is_active=True,
                packages__approval_status=ServicePackage.ApprovalStatus.APPROVED,
                packages__price__lte=requirement.maximum_budget,
            )
            candidates = (budget_filtered | location_filtered).distinct()
        else:
            candidates = location_filtered if event.venue else vendors
        candidates = candidates.distinct()[:60]
        vendor_list = list(candidates)
        scored = score_vendors(vendor_list, event.venue, requirement)
        vendor_map = {v.id: v for v in vendor_list}
        results = []
        for s in scored[:30]:
            v = vendor_map.get(s.vendor_id)
            if v is None:
                continue
            entry = serialize_vendor(v)
            entry["score"] = s.total
            entry["score_breakdown"] = {
                "category": s.category,
                "location": s.location,
                "budget": s.budget,
                "rating": s.rating,
                "completeness": s.completeness,
            }
            results.append(entry)
        return Response({"count": len(results), "results": results})


# ---------------------------------------------------------------------------
# Workspace upgrade / migration
# ---------------------------------------------------------------------------


class WorkspaceUpgradeStatusView(PlannerWorkspaceView):
    def get(self, request, event_id):
        from ..workspace_service import check_workspace_upgrade

        event = self.get_event(request, event_id)
        if not event:
            return self.not_found()
        result = check_workspace_upgrade(event)
        return Response(result)


class WorkspaceUpgradeView(PlannerWorkspaceView):
    def post(self, request, event_id):
        from ..workspace_service import migrate_event_workspace

        event = self.get_event(request, event_id)
        if not event:
            return self.not_found()
        result = migrate_event_workspace(event)
        return Response(result)
