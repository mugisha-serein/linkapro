"""Workspace CRUD views — generic collection/detail base and concrete workspace item views."""

from rest_framework import status
from rest_framework.response import Response

from ...models import (
    EventBudgetItem,
    EventDocument,
    EventQuestionAnswer,
    EventTask,
    EventTimelineItem,
    EventVendorRequirement,
)
from ...services import get_stage_repo
from ...workspace_serializers import (
    EventBudgetItemSerializer,
    EventDocumentSerializer,
    EventQuestionAnswerSerializer,
    EventTaskSerializer,
    EventTimelineItemSerializer,
    EventVendorRequirementSerializer,
)
from ...workspace_service import log_workspace_activity
from ..base import PlannerWorkspaceView, paginated_response


def _stage_for_event(event, stage_id):
    return get_stage_repo().get_by_id(stage_id) if stage_id else None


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
        # Route through application handler instead of direct ORM save
        from application.events.workspace.commands import CreateWorkspaceItemCommand
        from interface.events.services import get_workspace_command_handlers

        data = dict(request.data)
        if stage:
            data["stage"] = str(stage.id) if hasattr(stage, 'id') else data.get("stage")

        cmd = CreateWorkspaceItemCommand(
            event_id=event.id,
            actor_id=request.user.id,
            model_name=self.model._meta.model_name,
            data=data,
            stage_id=stage.id if stage else None,
        )
        handler = get_workspace_command_handlers()
        try:
            instance = handler.create_workspace_item(cmd)
        except Exception as exc:
            return Response(
                {"error": str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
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

        # Route through application handler instead of direct ORM mutation
        from application.events.workspace.commands import UpdateWorkspaceItemCommand
        from interface.events.services import get_workspace_command_handlers

        cmd = UpdateWorkspaceItemCommand(
            event_id=event.id,
            actor_id=request.user.id,
            item_id=object_id,
            model_name=self.model._meta.model_name,
            data=data,
            expected_version=client_version,
        )
        handler = get_workspace_command_handlers()
        try:
            saved_entity = handler.update_workspace_item(cmd)
        except ValueError as exc:
            error_msg = str(exc)
            if "Conflict" in error_msg or "version" in error_msg.lower():
                return Response(
                    {
                        "error": "Conflict",
                        "detail": "The record has been modified since you loaded it. Please refresh and try again.",
                    },
                    status=status.HTTP_409_CONFLICT,
                )
            return Response(
                {"error": error_msg}, status=status.HTTP_400_BAD_REQUEST,
            )

        # Re-fetch the Django ORM model for serialization (has select_related).
        instance = self.model.objects.filter(
            id=saved_entity.id, event_id=event.id
        ).select_related("stage").first()
        if instance is None:
            instance = saved_entity

        log_workspace_activity(
            event, request.user, f"{self.model._meta.model_name}_updated", instance
        )
        return Response(self.serializer_class(instance).data)

    def delete(self, request, event_id, object_id):
        event = self.get_event(request, event_id)
        if not event:
            return self.not_found()

        # Route through application handler instead of direct ORM delete
        from application.events.workspace.commands import DeleteWorkspaceItemCommand
        from interface.events.services import get_workspace_command_handlers

        cmd = DeleteWorkspaceItemCommand(
            event_id=event.id,
            actor_id=request.user.id,
            item_id=object_id,
            model_name=self.model._meta.model_name,
        )
        handler = get_workspace_command_handlers()
        try:
            handler.delete_workspace_item(cmd)
        except ValueError as exc:
            return Response(
                {"error": str(exc)},
                status=status.HTTP_404_NOT_FOUND if "not found" in str(exc).lower() else status.HTTP_400_BAD_REQUEST,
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
