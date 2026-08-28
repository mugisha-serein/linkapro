"""Core event CRUD views — list, create, detail, update, delete, lifecycle transitions, dashboard, vendor assignments."""

from django.core.exceptions import ImproperlyConfigured
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from application.events.budget.commands import UpdateBudgetLineCommand
from application.events.checklists.commands import UpdateChecklistItemCommand
from application.events.event.commands import (
    ArchiveEventCommand,
    CancelEventCommand,
    CloneEventCommand,
    CompleteEventCommand,
    DeleteEventCommand,
    RestoreEventCommand,
)
from application.events.guests.commands import DeleteGuestCommand, UpdateGuestCommand
from domain.events.budget.errors import (
    BudgetAmountExceedsLimit,
    BudgetLineNotFound,
    NegativeBudgetAmount,
)
from domain.events.checklists.errors import ChecklistNotFound, InvalidChecklistItem
from domain.events.event.errors import (
    EventNotFound,
    InvalidEventDate,
    InvalidEventDetails,
    InvalidStatusTransition,
    UnauthorizedMutation,
)
from domain.events.guests.errors import GuestNotFound, InvalidGuestEntry
from domain.events.timeline.errors import InvalidTimelineRange, TimelineBlockNotFound
from interface.common.api_responses import api_error
from interface.common.permissions import (
    IsBudgetLineOwner,
    IsChecklistItemOwner,
    IsEventCollaborator,
    IsEventOwner,
    IsGuestOwner,
    IsPlanner,
    IsTimelineBlockOwner,
    CanWriteEvent,
)
from interface.events.response_serializers import (
    _vendors_counts_for_events,
    serialize_budget_line_dto,
    serialize_checklist_dto,
    serialize_checklist_item_dto,
    serialize_dashboard_summary_dto,
    serialize_event_dto,
    serialize_event_vendor_assignment,
    serialize_guest_dto,
    serialize_timeline_block_dto,
)
from interface.events.serializers import (
    ArchiveEventSerializer,
    CancelEventSerializer,
    CloneEventSerializer,
    CompleteEventSerializer,
    CreateEventSerializer,
    RestoreEventSerializer,
    TransitionEventStatusSerializer,
    UpdateChecklistItemSerializer,
    UpdateEventSerializer,
    UpdateEventVendorAssignmentSerializer,
    UpdateGuestSerializer,
    UpdateTimelineBlockSerializer,
)
from interface.events.throttles import EventCreateThrottle
from interface.vendors.models import VendorProfile

from ..models import (
    Event,
    EventVendorAssignment,
    GuestEntry,
    TimelineBlock,
)
from ..models import Event as DjangoEvent
from ..serializers import (
    AddBudgetLineSerializer,
    AddChecklistItemSerializer,
    AddEventVendorAssignmentSerializer,
    AddGuestSerializer,
    AddTimelineBlockSerializer,
    CreateChecklistSerializer,
)
from ..services import get_command_handlers, get_query_handlers, get_unit_of_work

_NOT_FOUND_RESPONSE = Response({"error": "Not found"}, status=status.HTTP_404_NOT_FOUND)

from application.events.shared.authorization import AuthorizationError

# Domain errors that map to 400 responses.
_DOMAIN_ERRORS = (
    AuthorizationError,
    InvalidEventDetails,
    EventNotFound,
    UnauthorizedMutation,
    InvalidStatusTransition,
    InvalidEventDate,
)


# ---------------------------------------------------------------------------
# Event CRUD
# ---------------------------------------------------------------------------


class EventListCreateView(APIView):
    permission_classes = [IsAuthenticated, IsPlanner]
    throttle_classes = [EventCreateThrottle]

    def get(self, request):
        handlers = get_query_handlers()
        events = handlers.list_my_events(actor_id=request.user.id)
        status_filter = request.query_params.get("status")
        if status_filter:
            allowed = {s[0] for s in Event.Status.choices}
            requested = [s.strip() for s in status_filter.split(",")]
            invalid = set(requested) - allowed
            if invalid:
                return Response(
                    {
                        "status": f"Invalid status filter: {', '.join(invalid)}. "
                        f"Allowed: {', '.join(sorted(allowed))}"
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )
            events = [e for e in events if e.status in requested]
        vendors_counts = _vendors_counts_for_events([e.id for e in events])
        return Response([serialize_event_dto(e, vendors_counts) for e in events])

    def post(self, request):
        serializer = CreateEventSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            with get_unit_of_work() as uow:
                cmd = serializer.to_command(actor_id=request.user.id)
                handlers = get_command_handlers()
                event_dto = handlers.create_event(cmd)
                # Generate workspace inside the transaction so that
                # ImproperlyConfigured failures roll back the event.
                ws_country = serializer.validated_data.get("country") or ""
                ws_event_type = serializer.validated_data["event_type"]
                from ..workspace_service import generate_event_workspace
                from ..workspace_template_registry import registry
                if ws_country and registry.has_generator(
                    ws_event_type, ws_country
                ):
                    django_event = DjangoEvent.objects.get(id=event_dto.id)
                    generate_event_workspace(django_event)
                uow.commit()
        except ImproperlyConfigured as exc:
            return api_error(
                code="rwanda_wedding_template_missing",
                message="We could not prepare your wedding workspace. Please try again or contact support.",
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
                extra={"detail": str(exc)},
                request=request,
            )
        except _DOMAIN_ERRORS as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        vendors_counts = {event_dto.id: 0}
        return Response(
            serialize_event_dto(event_dto, vendors_counts), status=status.HTTP_201_CREATED
        )


class EventDetailView(APIView):
    # READ: any collaborator can view.  WRITE: owner or co_planner only.
    permission_classes = [IsAuthenticated, IsPlanner, IsEventOwner]

    def get(self, request, event_id):
        handlers = get_query_handlers()
        event_dto = handlers.get_event(event_id, actor_id=request.user.id)
        vendors_counts = _vendors_counts_for_events([event_dto.id])
        return Response(serialize_event_dto(event_dto, vendors_counts))

    def patch(self, request, event_id):
        from rest_framework import serializers as drf_serializers

        serializer = UpdateEventSerializer(data=request.data, partial=True)
        try:
            serializer.is_valid(raise_exception=True)
        except drf_serializers.ValidationError as exc:
            # Return serializer field errors in a consistent format
            # that the frontend can parse for both message and field errors.
            return api_error(
                code="validation_error",
                message="Please correct the highlighted fields and try again.",
                field_errors=exc.detail if isinstance(exc.detail, dict) else
                    {"non_field_errors": [str(exc.detail)]},
                status=status.HTTP_400_BAD_REQUEST,
                request=request,
            )
        try:
            with get_unit_of_work() as uow:
                cmd = serializer.to_command(event_id=event_id, actor_id=request.user.id)
                command_handlers = get_command_handlers()
                updated = command_handlers.update_event(cmd)
                uow.commit()
        except _DOMAIN_ERRORS as exc:
            return api_error(
                code="validation_error",
                message=str(exc),
                status=status.HTTP_400_BAD_REQUEST,
                request=request,
            )
        vendors_counts = _vendors_counts_for_events([updated.id])
        return Response(serialize_event_dto(updated, vendors_counts))

    def delete(self, request, event_id):
        try:
            with get_unit_of_work() as uow:
                command_handlers = get_command_handlers()
                command_handlers.delete_event(
                    DeleteEventCommand(event_id=event_id, actor_id=request.user.id)
                )
                uow.commit()
        except _DOMAIN_ERRORS as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(status=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------------------
# Dedicated Lifecycle Endpoints
# ---------------------------------------------------------------------------


class _LifecycleEndpointBase(APIView):
    """Base class for dedicated lifecycle action endpoints."""

    permission_classes = [IsAuthenticated, IsPlanner, IsEventOwner]
    serializer_class = None
    handler_method = None

    def post(self, request, event_id):
        serializer = self.serializer_class(data=request.data)
        serializer.is_valid(raise_exception=True)
        cmd = serializer.to_command(event_id=event_id, actor_id=request.user.id)
        command_handlers = get_command_handlers()
        try:
            with get_unit_of_work() as uow:
                result = getattr(command_handlers, self.handler_method)(cmd)
                uow.commit()
        except _DOMAIN_ERRORS as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        if result is None:
            # Delete returns None
            return Response(status=status.HTTP_204_NO_CONTENT)
        vendors_counts = _vendors_counts_for_events([result.id])
        return Response(serialize_event_dto(result, vendors_counts))


class EventCompleteView(_LifecycleEndpointBase):
    """POST /events/{id}/complete/ — ACTIVE → COMPLETED."""

    serializer_class = CompleteEventSerializer
    handler_method = "complete_event"


class EventCancelView(_LifecycleEndpointBase):
    """POST /events/{id}/cancel/ — ACTIVE → CANCELLED."""

    serializer_class = CancelEventSerializer
    handler_method = "cancel_event"


class EventArchiveView(_LifecycleEndpointBase):
    """POST /events/{id}/archive/ — COMPLETED → ARCHIVED."""

    serializer_class = ArchiveEventSerializer
    handler_method = "archive_event"


class EventRestoreView(_LifecycleEndpointBase):
    """POST /events/{id}/restore/ — deleted ACTIVE → ACTIVE."""

    serializer_class = RestoreEventSerializer
    handler_method = "restore_event"


class EventCloneView(APIView):
    """POST /events/{id}/clone/ — Clone event into new ACTIVE event."""

    permission_classes = [IsAuthenticated, IsPlanner]

    def post(self, request, event_id):
        serializer = CloneEventSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        cmd = serializer.to_command(event_id=event_id, actor_id=request.user.id)
        command_handlers = get_command_handlers()
        try:
            with get_unit_of_work() as uow:
                new_event = command_handlers.clone_event(cmd)
                # Generate workspace for the clone if applicable
                from ..workspace_service import generate_event_workspace
                from ..workspace_template_registry import registry
                django_event = DjangoEvent.objects.get(id=new_event.id)
                if registry.has_generator(django_event.event_type, django_event.country):
                    try:
                        generate_event_workspace(django_event)
                    except Exception:
                        pass  # workspace generation is best-effort for clones
                uow.commit()
        except _DOMAIN_ERRORS as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        vendors_counts = _vendors_counts_for_events([new_event.id])
        return Response(
            serialize_event_dto(new_event, vendors_counts), status=status.HTTP_201_CREATED
        )


# ---------------------------------------------------------------------------
# Legacy generic status transition (kept for backward compat / bulk-status)
# ---------------------------------------------------------------------------


class _EventOwnerOrTransition(IsEventOwner):
    """IsEventOwner with writable check disabled — used by status transition view."""

    enforce_writable = False


class EventStatusTransitionView(APIView):
    """Transition an event's lifecycle status (generic endpoint)."""

    permission_classes = [IsAuthenticated, IsPlanner, _EventOwnerOrTransition]

    def post(self, request, event_id):
        serializer = TransitionEventStatusSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        cmd = serializer.to_command(event_id=event_id, actor_id=request.user.id)
        command_handlers = get_command_handlers()
        try:
            with get_unit_of_work() as uow:
                updated = command_handlers.transition_status(cmd)
                uow.commit()
        except _DOMAIN_ERRORS as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        vendors_counts = _vendors_counts_for_events([updated.id])
        return Response(serialize_event_dto(updated, vendors_counts))


class EventBulkStatusTransitionView(APIView):
    """Bulk-transition multiple events to the same status."""

    permission_classes = [IsAuthenticated, IsPlanner]

    def post(self, request):
        event_ids = request.data.get("event_ids", [])
        if not event_ids or not isinstance(event_ids, list):
            return Response(
                {"event_ids": ["This field is required and must be a non-empty list."]},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Validate status through the serializer — single source of truth
        # for valid status choices, consistent with the single-event transition.
        status_serializer = TransitionEventStatusSerializer(data=request.data)
        status_serializer.is_valid(raise_exception=True)

        events = Event.objects.filter(
            id__in=event_ids,
            planner=request.user,
            is_deleted=False,
        )
        found_ids = {str(e.id) for e in events}
        not_found = [eid for eid in event_ids if eid not in found_ids]

        command_handlers = get_command_handlers()
        results = {"succeeded": [], "failed": []}

        for event in events:
            try:
                with get_unit_of_work() as uow:
                    cmd = status_serializer.to_command(
                        event_id=event.id, actor_id=request.user.id,
                    )
                    command_handlers.transition_status(cmd)
                    uow.commit()
                results["succeeded"].append(str(event.id))
            except _DOMAIN_ERRORS as exc:
                results["failed"].append({"id": str(event.id), "error": str(exc)})
            except Exception as exc:
                results["failed"].append({"id": str(event.id), "error": str(exc)})

        if not_found:
            for eid in not_found:
                results["failed"].append({"id": eid, "error": "Event not found."})

        return Response(results)


# ---------------------------------------------------------------------------
# Dashboard
# ---------------------------------------------------------------------------


class DashboardSummaryView(APIView):
    permission_classes = [IsAuthenticated, IsPlanner]

    def get(self, request):
        handlers = get_query_handlers()
        summary = handlers.get_dashboard_summary(request.user.id)
        data = serialize_dashboard_summary_dto(summary)
        data["vendors_linked_count"] = (
            EventVendorAssignment.objects.filter(event__planner=request.user)
            .values("vendor_id")
            .distinct()
            .count()
        )
        return Response(data)


# ---------------------------------------------------------------------------
# Checklists
# ---------------------------------------------------------------------------


# Checklist domain errors that map to 400 responses.
from domain.events.checklists.errors import (
    ChecklistCompletedError,
    ChecklistNotDeletable,
    ChecklistNotEditable,
    InvalidChecklistDueDate,
)
_CHECKLIST_DOMAIN_ERRORS = (
    InvalidEventDetails,
    EventNotFound,
    UnauthorizedMutation,
    InvalidChecklistItem,
    ChecklistNotFound,
    ChecklistCompletedError,
    ChecklistNotDeletable,
    ChecklistNotEditable,
    InvalidChecklistDueDate,
    AuthorizationError,
)


class ChecklistListCreateView(APIView):
    # READ: any collaborator.  WRITE: owner or co_planner.
    permission_classes = [IsAuthenticated, IsPlanner, IsEventOwner]

    def get(self, request, event_id):
        handlers = get_query_handlers()
        checklists = handlers.list_checklists_by_event(event_id)
        return Response(
            [serialize_checklist_dto(checklist) for checklist in checklists]
        )

    def post(self, request, event_id):
        serializer = CreateChecklistSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            with get_unit_of_work() as uow:
                cmd = serializer.to_command(event_id=event_id, actor_id=request.user.id)
                command_handlers = get_command_handlers()
                checklist = command_handlers.create_checklist(cmd)
                uow.commit()
        except _CHECKLIST_DOMAIN_ERRORS as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(
            serialize_checklist_dto(checklist), status=status.HTTP_201_CREATED
        )


class ChecklistItemListCreateView(APIView):
    permission_classes = [IsAuthenticated, IsPlanner, IsChecklistItemOwner]

    def get(self, request, checklist_id):
        handlers = get_query_handlers()
        checklist = handlers.get_checklist(checklist_id)
        if not checklist:
            return _NOT_FOUND_RESPONSE
        items = handlers.list_checklist_items(checklist_id)
        return Response([serialize_checklist_item_dto(item) for item in items])

    def post(self, request, checklist_id):
        handlers = get_query_handlers()
        checklist = handlers.get_checklist(checklist_id)
        if not checklist:
            return _NOT_FOUND_RESPONSE
        serializer = AddChecklistItemSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            with get_unit_of_work() as uow:
                cmd = serializer.to_command(
                    checklist_id=checklist_id,
                    event_id=checklist.event_id,
                    actor_id=request.user.id,
                )
                command_handlers = get_command_handlers()
                item = command_handlers.add_checklist_item(cmd)
                uow.commit()
        except _CHECKLIST_DOMAIN_ERRORS as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(
            serialize_checklist_item_dto(item), status=status.HTTP_201_CREATED
        )


class ChecklistItemDetailView(APIView):
    permission_classes = [IsAuthenticated, IsPlanner, IsChecklistItemOwner]

    def patch(self, request, item_id):
        handlers = get_query_handlers()
        item = handlers.checklist_item_repo.get_by_id(item_id)
        if not item:
            return _NOT_FOUND_RESPONSE
        serializer = UpdateChecklistItemSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            with get_unit_of_work() as uow:
                cmd = UpdateChecklistItemCommand(
                    item_id=item.id,
                    actor_id=request.user.id,
                    description=serializer.validated_data.get("description"),
                    status=serializer.validated_data.get("status"),
                    due_date=serializer.validated_data.get("due_date"),
                    assigned_to=serializer.validated_data.get("assigned_to"),
                )
                command_handlers = get_command_handlers()
                saved = command_handlers.update_checklist_item(cmd)
                uow.commit()
        except _CHECKLIST_DOMAIN_ERRORS as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(serialize_checklist_item_dto(saved))


class ChecklistDetailView(APIView):
    """PATCH to update checklist details (name, due_date, priority, assigned_to, category).

    Only unfinished (PENDING/OVERDUE) checklists can be edited.
    COMPLETED checklists reject all edits.
    """
    permission_classes = [IsAuthenticated, IsPlanner, IsEventOwner]

    def patch(self, request, event_id, checklist_id):
        from interface.events.serializers import UpdateChecklistSerializer

        serializer = UpdateChecklistSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            with get_unit_of_work() as uow:
                cmd = serializer.to_command(
                    checklist_id=checklist_id,
                    event_id=event_id,
                    actor_id=request.user.id,
                )
                command_handlers = get_command_handlers()
                checklist = command_handlers.update_checklist(cmd)
                uow.commit()
        except _CHECKLIST_DOMAIN_ERRORS as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(serialize_checklist_dto(checklist))


class ChecklistCompleteView(APIView):
    """POST to mark a checklist as completed."""
    permission_classes = [IsAuthenticated, IsPlanner, IsEventOwner]

    def post(self, request, event_id, checklist_id):
        from application.events.checklists.commands import CompleteChecklistCommand
        try:
            with get_unit_of_work() as uow:
                cmd = CompleteChecklistCommand(
                    checklist_id=checklist_id,
                    event_id=event_id,
                    actor_id=request.user.id,
                )
                command_handlers = get_command_handlers()
                checklist = command_handlers.complete_checklist(cmd)
                uow.commit()
        except _CHECKLIST_DOMAIN_ERRORS as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(serialize_checklist_dto(checklist))


# ---------------------------------------------------------------------------
# Budget lines
# ---------------------------------------------------------------------------


class BudgetLineListCreateView(APIView):
    # READ: any collaborator.  WRITE: owner or co_planner.
    permission_classes = [IsAuthenticated, IsPlanner, IsEventOwner]

    def get(self, request, event_id):
        handlers = get_query_handlers()
        lines = handlers.list_budget_lines(event_id)
        return Response([serialize_budget_line_dto(line) for line in lines])

    def post(self, request, event_id):
        from interface.events.serializers import AddBudgetLineSerializer
        serializer = AddBudgetLineSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            with get_unit_of_work() as uow:
                cmd = serializer.to_command(event_id=event_id, actor_id=request.user.id)
                command_handlers = get_command_handlers()
                line = command_handlers.add_budget_line(cmd)
                uow.commit()
        except (
            AuthorizationError,
            InvalidEventDetails,
            EventNotFound,
            UnauthorizedMutation,
            NegativeBudgetAmount,
            BudgetAmountExceedsLimit,
            BudgetLineNotFound,
        ) as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(serialize_budget_line_dto(line), status=status.HTTP_201_CREATED)


class BudgetLineDetailView(APIView):
    permission_classes = [IsAuthenticated, IsPlanner, IsBudgetLineOwner]

    def patch(self, request, line_id):
        handlers = get_query_handlers()
        line = handlers.budget_repo.get_by_id(line_id)
        if not line:
            return _NOT_FOUND_RESPONSE
        from interface.events.serializers import AddBudgetLineSerializer
        serializer = AddBudgetLineSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        try:
            with get_unit_of_work() as uow:
                cmd = UpdateBudgetLineCommand(
                    line_id=line.id,
                    actor_id=request.user.id,
                    estimated_cost=serializer.validated_data.get("estimated_cost", None),
                    actual_cost=serializer.validated_data["actual_cost"]
                    if serializer.validated_data.get("actual_cost") is not None
                    else None,
                    notes=serializer.validated_data.get("notes"),
                )
                command_handlers = get_command_handlers()
                updated = command_handlers.update_budget_line(cmd)
                uow.commit()
        except (
            AuthorizationError,
            InvalidEventDetails,
            EventNotFound,
            UnauthorizedMutation,
            NegativeBudgetAmount,
            BudgetAmountExceedsLimit,
            BudgetLineNotFound,
        ) as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(serialize_budget_line_dto(updated))


# ---------------------------------------------------------------------------
# Guests
# ---------------------------------------------------------------------------


class GuestListCreateView(APIView):
    # READ: any collaborator.  WRITE: owner or co_planner.
    permission_classes = [IsAuthenticated, IsPlanner, IsEventOwner]

    def get(self, request, event_id):
        handlers = get_query_handlers()
        guests = handlers.list_guests(event_id)
        return Response([serialize_guest_dto(guest) for guest in guests])

    def post(self, request, event_id):
        serializer = AddGuestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            with get_unit_of_work() as uow:
                cmd = serializer.to_command(event_id=event_id, actor_id=request.user.id)
                command_handlers = get_command_handlers()
                guest = command_handlers.add_guest(cmd)
                uow.commit()
        except (
            InvalidEventDetails,
            EventNotFound,
            UnauthorizedMutation,
            InvalidGuestEntry,
            GuestNotFound,
        ) as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(serialize_guest_dto(guest), status=status.HTTP_201_CREATED)


class GuestDetailView(APIView):
    permission_classes = [IsAuthenticated, IsPlanner, IsGuestOwner]

    def patch(self, request, guest_id):
        guest = GuestEntry.objects.filter(id=guest_id).first()
        if not guest:
            return _NOT_FOUND_RESPONSE
        serializer = UpdateGuestSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        try:
            with get_unit_of_work() as uow:
                data = serializer.validated_data
                cmd = UpdateGuestCommand(
                    guest_id=guest.id,
                    event_id=guest.event_id,
                    actor_id=request.user.id,
                    full_name=data.get("full_name"),
                    email=data.get("email"),
                    phone=data.get("phone"),
                    rsvp_status=data.get("rsvp_status"),
                    dietary_restrictions=data.get("dietary_restrictions"),
                    plus_one=data.get("plus_one"),
                    table_assignment=data.get("table_assignment"),
                    notes=data.get("notes"),
                )
                updated = get_command_handlers().update_guest(cmd)
                uow.commit()
        except (
            InvalidEventDetails,
            EventNotFound,
            UnauthorizedMutation,
            InvalidGuestEntry,
            GuestNotFound,
        ) as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(serialize_guest_dto(updated))

    def delete(self, request, guest_id):
        guest = GuestEntry.objects.filter(id=guest_id).first()
        if not guest:
            return _NOT_FOUND_RESPONSE
        try:
            with get_unit_of_work() as uow:
                cmd = DeleteGuestCommand(guest_id=guest.id, event_id=guest.event_id, actor_id=request.user.id)
                get_command_handlers().delete_guest(cmd)
                uow.commit()
        except (
            InvalidEventDetails,
            EventNotFound,
            UnauthorizedMutation,
            InvalidGuestEntry,
            GuestNotFound,
        ) as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(status=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------------------
# Timeline blocks
# ---------------------------------------------------------------------------


class TimelineBlockListCreateView(APIView):
    # READ: any collaborator.  WRITE: owner or co_planner.
    permission_classes = [IsAuthenticated, IsPlanner, IsEventOwner]

    def get(self, request, event_id):
        handlers = get_query_handlers()
        blocks = handlers.list_timeline_blocks(event_id)
        return Response([serialize_timeline_block_dto(block) for block in blocks])

    def post(self, request, event_id):
        serializer = AddTimelineBlockSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            with get_unit_of_work() as uow:
                cmd = serializer.to_command(event_id=event_id, actor_id=request.user.id)
                command_handlers = get_command_handlers()
                block = command_handlers.add_timeline_block(cmd)
                uow.commit()
        except (
            AuthorizationError,
            InvalidEventDetails,
            EventNotFound,
            UnauthorizedMutation,
            InvalidTimelineRange,
            TimelineBlockNotFound,
        ) as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(
            serialize_timeline_block_dto(block), status=status.HTTP_201_CREATED
        )


class TimelineBlockDetailView(APIView):
    permission_classes = [IsAuthenticated, IsPlanner, IsTimelineBlockOwner]

    def patch(self, request, block_id):
        block = TimelineBlock.objects.filter(id=block_id).first()
        if not block:
            return _NOT_FOUND_RESPONSE
        serializer = UpdateTimelineBlockSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            with get_unit_of_work() as uow:
                from application.events.timeline.commands import (
                    UpdateTimelineBlockCommand,
                )

                cmd = UpdateTimelineBlockCommand(
                    block_id=block.id,
                    event_id=block.event_id,
                    title=serializer.validated_data.get("title"),
                    start_time=serializer.validated_data.get("start_time"),
                    end_time=serializer.validated_data.get("end_time"),
                    description=serializer.validated_data.get("description"),
                    location=serializer.validated_data.get("location"),
                    order=serializer.validated_data.get("order"),
                )
                command_handlers = get_command_handlers()
                updated = command_handlers.update_timeline_block(cmd)
                uow.commit()
        except (
            AuthorizationError,
            InvalidEventDetails,
            EventNotFound,
            UnauthorizedMutation,
            InvalidTimelineRange,
            TimelineBlockNotFound,
        ) as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(serialize_timeline_block_dto(updated))


# ---------------------------------------------------------------------------
# Vendor assignments
# ---------------------------------------------------------------------------


class EventVendorAssignmentListCreateView(APIView):
    # READ: any collaborator.  WRITE: owner or co_planner.
    permission_classes = [IsAuthenticated, IsPlanner, IsEventOwner]

    def get(self, request, event_id):
        assignments = (
            EventVendorAssignment.objects.filter(event_id=event_id)
            .select_related("vendor")
            .order_by("-created_at")
        )
        return Response([serialize_event_vendor_assignment(a) for a in assignments])

    def post(self, request, event_id):
        event = request.event
        serializer = AddEventVendorAssignmentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        vendor = VendorProfile.objects.filter(
            id=serializer.validated_data["vendor_id"]
        ).first()
        if not vendor:
            return Response(
                {"vendor_id": ["Vendor not found."]}, status=status.HTTP_400_BAD_REQUEST
            )
        try:
            with get_unit_of_work() as uow:
                assignment = (
                    EventVendorAssignment.objects.filter(event=event, vendor=vendor)
                    .select_related("vendor")
                    .first()
                )
                if assignment:
                    return Response(serialize_event_vendor_assignment(assignment))
                assignment = EventVendorAssignment.objects.create(
                    event=event,
                    vendor=vendor,
                    notes=serializer.validated_data.get("notes"),
                )
                assignment.vendor = vendor
                uow.commit()
        except Exception as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(
            serialize_event_vendor_assignment(assignment),
            status=status.HTTP_201_CREATED,
        )


class EventVendorAssignmentDetailView(APIView):
    # READ: any collaborator.  WRITE: owner or co_planner.
    permission_classes = [IsAuthenticated, IsPlanner, IsEventOwner]

    def _get_assignment(self, event_id, assignment_id):
        return (
            EventVendorAssignment.objects.filter(id=assignment_id, event_id=event_id)
            .select_related("vendor")
            .first()
        )

    def patch(self, request, event_id, assignment_id):
        assignment = self._get_assignment(event_id, assignment_id)
        if not assignment:
            return _NOT_FOUND_RESPONSE
        serializer = UpdateEventVendorAssignmentSerializer(
            data=request.data, partial=True
        )
        serializer.is_valid(raise_exception=True)
        try:
            with get_unit_of_work() as uow:
                for field in ("status", "notes"):
                    if field in serializer.validated_data:
                        setattr(assignment, field, serializer.validated_data[field])
                assignment.save()
                uow.commit()
        except Exception as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(serialize_event_vendor_assignment(assignment))

    def delete(self, request, event_id, assignment_id):
        assignment = self._get_assignment(event_id, assignment_id)
        if not assignment:
            return _NOT_FOUND_RESPONSE
        try:
            with get_unit_of_work() as uow:
                assignment.delete()
                uow.commit()
        except Exception as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(status=status.HTTP_204_NO_CONTENT)
