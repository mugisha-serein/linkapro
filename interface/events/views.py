from django.conf import settings as django_settings
from django.core.exceptions import ImproperlyConfigured
from django.db.models import Count
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from application.events.budget.commands import UpdateBudgetLineCommand
from application.events.checklists.commands import UpdateChecklistItemCommand
from application.events.checklists.dtos import ChecklistDTO, ChecklistItemDTO
from application.events.event.commands import (
    DeleteEventCommand,
    TransitionEventStatusCommand,
)
from application.events.event.dtos import DashboardSummaryDTO
from application.events.guests.commands import UpdateGuestCommand
from application.events.guests.dtos import GuestEntryDTO
from domain.events.event.errors import EventNotFound, InvalidEventDetails
from interface.common.api_responses import api_error
from interface.common.permissions import (
    IsBudgetLineOwner,
    IsChecklistItemOwner,
    IsEventOwner,
    IsGuestOwner,
    IsPlanner,
    IsTimelineBlockOwner,
)
from interface.events.throttles import EventCreateThrottle
from interface.vendors.models import VendorProfile

from .models import (
    Event,
    EventActivityLog,
    EventVendorAssignment,
    GuestEntry,
    TimelineBlock,
)
from .serializers import (
    AddBudgetLineSerializer,
    AddChecklistItemSerializer,
    AddEventVendorAssignmentSerializer,
    AddGuestSerializer,
    AddTimelineBlockSerializer,
    CreateChecklistSerializer,
    CreateEventSerializer,
    TransitionEventStatusSerializer,
    UpdateChecklistItemSerializer,
    UpdateEventSerializer,
    UpdateEventVendorAssignmentSerializer,
    UpdateGuestSerializer,
    UpdateTimelineBlockSerializer,
)
from .services import get_command_handlers, get_query_handlers, get_unit_of_work
from .workspace_service import generate_event_workspace
from .workspace_template_registry import registry

_NOT_FOUND_RESPONSE = Response({"error": "Not found"}, status=status.HTTP_404_NOT_FOUND)


class EventListCreateView(APIView):
    permission_classes = [IsAuthenticated, IsPlanner]
    throttle_classes = [EventCreateThrottle]

    def get(self, request):
        handlers = get_query_handlers()
        events = handlers.list_events_by_planner(request.user.id)
        # Optional status filter: ?status=active or ?status=draft,active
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
                cmd = serializer.to_command(planner_id=request.user.id)
                handlers = get_command_handlers()
                event_dto = handlers.create_event(cmd)
                event = Event.objects.select_for_update().get(id=event_dto.id)
                event.country = serializer.validated_data.get(
                    "country",
                    getattr(django_settings, "DEFAULT_EVENT_COUNTRY", "Rwanda"),
                )
                event.currency = serializer.validated_data.get(
                    "currency",
                    getattr(django_settings, "DEFAULT_CURRENCY", "RWF"),
                )
                event.save(update_fields=["country", "currency", "updated_at"])
                if registry.has_generator(event.event_type, event.country):
                    generate_event_workspace(event)
                EventActivityLog.objects.create(
                    event=event,
                    actor=request.user,
                    actor_email=request.user.email,
                    action="event_created",
                    entity_type="event",
                    entity_id=event.id,
                    details={"event_type": event.event_type, "country": event.country},
                )
                uow.commit()
        except ImproperlyConfigured as exc:
            return api_error(
                code="rwanda_wedding_template_missing",
                message="We could not prepare your wedding workspace. Please try again or contact support.",
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
                extra={"detail": str(exc)},
                request=request,
            )
        vendors_counts = {event.id: 0}
        return Response(
            serialize_event_dto(event, vendors_counts), status=status.HTTP_201_CREATED
        )


class EventDetailView(APIView):
    permission_classes = [IsAuthenticated, IsPlanner, IsEventOwner]

    def get(self, request, event_id):
        handlers = get_query_handlers()
        event_dto = handlers.get_event(event_id)
        if not event_dto:
            return _NOT_FOUND_RESPONSE
        vendors_counts = _vendors_counts_for_events([event_dto.id])
        return Response(serialize_event_dto(event_dto, vendors_counts))

    def patch(self, request, event_id):
        serializer = UpdateEventSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        cmd = serializer.to_command(event_id=event_id)
        command_handlers = get_command_handlers()
        updated = command_handlers.update_event(cmd)
        update_fields = []
        if "country" in serializer.validated_data:
            update_fields.append("country")
        if "currency" in serializer.validated_data:
            update_fields.append("currency")
        if update_fields:
            update_fields.append("updated_at")
            Event.objects.filter(id=event_id).update(
                **{
                    f: serializer.validated_data[f]
                    for f in update_fields
                    if f != "updated_at"
                },
                updated_at=timezone.now(),
            )
        vendors_counts = _vendors_counts_for_events([updated.id])
        return Response(serialize_event_dto(updated, vendors_counts))

    def delete(self, request, event_id):
        command_handlers = get_command_handlers()
        command_handlers.delete_event(DeleteEventCommand(event_id=event_id))
        return Response(status=status.HTTP_204_NO_CONTENT)


class _EventOwnerOrTransition(IsEventOwner):
    """IsEventOwner with writable check disabled — used by status transition view."""

    enforce_writable = False


class EventStatusTransitionView(APIView):
    """Transition an event's lifecycle status (draft → active → completed → archived, etc.).

    POST /events/<event_id>/status/
    {"status": "active"}
    """

    permission_classes = [IsAuthenticated, IsPlanner, _EventOwnerOrTransition]

    def post(self, request, event_id):
        serializer = TransitionEventStatusSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        cmd = serializer.to_command(event_id=event_id)
        command_handlers = get_command_handlers()
        try:
            updated = command_handlers.transition_status(cmd)
        except (InvalidEventDetails, EventNotFound) as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        vendors_counts = _vendors_counts_for_events([updated.id])
        return Response(serialize_event_dto(updated, vendors_counts))


class EventBulkStatusTransitionView(APIView):
    """Bulk-transition multiple events to the same status.

    POST /events/bulk-status/
    {"event_ids": ["uuid1", "uuid2"], "status": "archived"}
    """

    permission_classes = [IsAuthenticated, IsPlanner]

    def post(self, request):
        event_ids = request.data.get("event_ids", [])
        target_status = request.data.get("status")

        if not event_ids or not isinstance(event_ids, list):
            return Response(
                {"event_ids": ["This field is required and must be a non-empty list."]},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not target_status:
            return Response(
                {"status": ["This field is required."]},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Validate target status against allowed choices.
        valid_statuses = {s[0] for s in Event.Status.choices}
        if target_status not in valid_statuses:
            return Response(
                {
                    "status": f"Invalid status. Allowed: {', '.join(sorted(valid_statuses))}"
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Fetch events owned by this planner.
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
                cmd = TransitionEventStatusCommand(
                    event_id=event.id, target_status=target_status
                )
                command_handlers.transition_status(cmd)
                results["succeeded"].append(str(event.id))
            except (InvalidEventDetails, EventNotFound) as exc:
                results["failed"].append({"id": str(event.id), "error": str(exc)})

        if not_found:
            for eid in not_found:
                results["failed"].append({"id": eid, "error": "Event not found."})

        return Response(results)


class ChecklistListCreateView(APIView):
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
        cmd = serializer.to_command(event_id=event_id)
        command_handlers = get_command_handlers()
        checklist = command_handlers.create_checklist(cmd)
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
        cmd = serializer.to_command(checklist_id=checklist_id)
        command_handlers = get_command_handlers()
        item = command_handlers.add_checklist_item(cmd)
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
        cmd = UpdateChecklistItemCommand(
            item_id=item.id,
            description=serializer.validated_data.get("description"),
            status=serializer.validated_data.get("status"),
            due_date=serializer.validated_data.get("due_date"),
            assigned_to=serializer.validated_data.get("assigned_to"),
        )

        command_handlers = get_command_handlers()
        saved = command_handlers.update_checklist_item(cmd)
        return Response(serialize_checklist_item_dto(saved))


class BudgetLineListCreateView(APIView):
    permission_classes = [IsAuthenticated, IsPlanner, IsEventOwner]

    def get(self, request, event_id):
        handlers = get_query_handlers()
        lines = handlers.list_budget_lines(event_id)
        return Response([serialize_budget_line_dto(line) for line in lines])

    def post(self, request, event_id):
        serializer = AddBudgetLineSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        cmd = serializer.to_command(event_id=event_id)
        command_handlers = get_command_handlers()
        line = command_handlers.add_budget_line(cmd)
        return Response(serialize_budget_line_dto(line), status=status.HTTP_201_CREATED)


class BudgetLineDetailView(APIView):
    permission_classes = [IsAuthenticated, IsPlanner, IsBudgetLineOwner]

    def patch(self, request, line_id):
        handlers = get_query_handlers()
        line = handlers.budget_repo.get_by_id(line_id)
        if not line:
            return _NOT_FOUND_RESPONSE

        serializer = AddBudgetLineSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        cmd = UpdateBudgetLineCommand(
            line_id=line.id,
            estimated_cost=serializer.validated_data.get("estimated_cost", None),
            actual_cost=serializer.validated_data["actual_cost"]
            if serializer.validated_data.get("actual_cost") is not None
            else None,
            notes=serializer.validated_data.get("notes"),
        )
        command_handlers = get_command_handlers()
        updated = command_handlers.update_budget_line(cmd)
        return Response(serialize_budget_line_dto(updated))


class GuestListCreateView(APIView):
    permission_classes = [IsAuthenticated, IsPlanner, IsEventOwner]

    def get(self, request, event_id):
        handlers = get_query_handlers()
        guests = handlers.list_guests(event_id)
        return Response([serialize_guest_dto(guest) for guest in guests])

    def post(self, request, event_id):
        serializer = AddGuestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        cmd = serializer.to_command(event_id=event_id)
        command_handlers = get_command_handlers()
        guest = command_handlers.add_guest(cmd)
        return Response(serialize_guest_dto(guest), status=status.HTTP_201_CREATED)


class GuestDetailView(APIView):
    permission_classes = [IsAuthenticated, IsPlanner, IsGuestOwner]

    def patch(self, request, guest_id):
        guest = GuestEntry.objects.filter(id=guest_id).first()
        if not guest:
            return _NOT_FOUND_RESPONSE

        serializer = UpdateGuestSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        cmd = UpdateGuestCommand(
            guest_id=guest.id,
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
        return Response(serialize_guest_dto(updated))


class TimelineBlockListCreateView(APIView):
    permission_classes = [IsAuthenticated, IsPlanner, IsEventOwner]

    def get(self, request, event_id):
        handlers = get_query_handlers()
        blocks = handlers.list_timeline_blocks(event_id)
        return Response([serialize_timeline_block_dto(block) for block in blocks])

    def post(self, request, event_id):
        serializer = AddTimelineBlockSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        cmd = serializer.to_command(event_id=event_id)
        command_handlers = get_command_handlers()
        block = command_handlers.add_timeline_block(cmd)
        return Response(
            serialize_timeline_block_dto(block), status=status.HTTP_201_CREATED
        )


class TimelineBlockDetailView(APIView):
    permission_classes = [IsAuthenticated, IsPlanner, IsTimelineBlockOwner]

    def patch(self, request, block_id):
        block = TimelineBlock.objects.filter(id=block_id).first()
        if not block:
            return _NOT_FOUND_RESPONSE

        serializer = UpdateTimelineBlockSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        for field, value in serializer.validated_data.items():
            setattr(block, field, value)
        block.save()

        return Response(serialize_timeline_block_dto(block))


class EventVendorAssignmentListCreateView(APIView):
    permission_classes = [IsAuthenticated, IsPlanner, IsEventOwner]

    def get(self, request, event_id):
        assignments = (
            EventVendorAssignment.objects.filter(event_id=event_id)
            .select_related("vendor")
            .order_by("-created_at")
        )
        return Response(
            [
                serialize_event_vendor_assignment(assignment)
                for assignment in assignments
            ]
        )

    def post(self, request, event_id):
        event = request.event  # set by IsEventOwner
        serializer = AddEventVendorAssignmentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        vendor = VendorProfile.objects.filter(
            id=serializer.validated_data["vendor_id"]
        ).first()
        if not vendor:
            return Response(
                {"vendor_id": ["Vendor not found."]}, status=status.HTTP_400_BAD_REQUEST
            )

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
        return Response(
            serialize_event_vendor_assignment(assignment),
            status=status.HTTP_201_CREATED,
        )


class EventVendorAssignmentDetailView(APIView):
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
        for field in ("status", "notes"):
            if field in serializer.validated_data:
                setattr(assignment, field, serializer.validated_data[field])
        assignment.save()
        return Response(serialize_event_vendor_assignment(assignment))

    def delete(self, request, event_id, assignment_id):
        assignment = self._get_assignment(event_id, assignment_id)
        if not assignment:
            return _NOT_FOUND_RESPONSE

        assignment.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


def _require_event_writable(event) -> Response | None:
    """Return an error Response if the event is in a terminal status, else None."""
    terminal = {Event.Status.ARCHIVED, Event.Status.CANCELLED}
    if event.status in terminal:
        return Response(
            {"error": f"Event is '{event.status}' and cannot be modified."},
            status=status.HTTP_409_CONFLICT,
        )
    return None


def _vendors_counts_for_events(
    event_ids: list,
) -> dict:
    """Batch-compute vendor assignment counts for a list of event IDs.

    Returns a dict ``{event_id: count}`` using a single aggregate query
    instead of one ``COUNT`` per event (N+1).
    """
    if not event_ids:
        return {}
    rows = (
        EventVendorAssignment.objects.filter(event_id__in=event_ids)
        .values("event_id")
        .annotate(vendor_count=Count("id"))
    )
    return {row["event_id"]: row["vendor_count"] for row in rows}


def serialize_event_dto(dto, vendors_counts=None):
    vendors_counts = vendors_counts or {}
    return {
        "id": str(dto.id),
        "planner_id": str(dto.planner_id),
        "name": dto.name,
        "event_type": dto.event_type,
        "event_date": dto.event_date.isoformat(),
        "venue": dto.venue,
        "expected_guests": dto.expected_guests,
        "total_budget": str(dto.total_budget),
        "currency": getattr(dto, "currency", None)
        or Event.objects.filter(id=dto.id).values_list("currency", flat=True).first()
        or getattr(django_settings, "DEFAULT_CURRENCY", "RWF"),
        "country": getattr(dto, "country", None)
        or Event.objects.filter(id=dto.id).values_list("country", flat=True).first(),
        "status": getattr(dto, "status", Event.Status.ACTIVE),
        "created_at": dto.created_at.isoformat(),
        "updated_at": dto.updated_at.isoformat(),
        "vendors_count": vendors_counts.get(dto.id, getattr(dto, "vendors_count", 0)),
        "progress_percent": getattr(dto, "progress_percent", 0.0),
    }


def serialize_checklist_dto(dto: ChecklistDTO):
    return {
        "id": str(dto.id),
        "event_id": str(dto.event_id),
        "name": dto.name,
        "created_at": getattr(dto, "created_at", None).isoformat()
        if getattr(dto, "created_at", None)
        else None,
        "updated_at": getattr(dto, "updated_at", None).isoformat()
        if getattr(dto, "updated_at", None)
        else None,
    }


def serialize_checklist_item_dto(dto: ChecklistItemDTO):
    return {
        "id": str(dto.id),
        "checklist_id": str(dto.checklist_id),
        "description": dto.description,
        "status": dto.status,
        "due_date": dto.due_date.isoformat() if dto.due_date else None,
        "assigned_to": dto.assigned_to,
        "order": dto.order,
        "created_at": dto.created_at.isoformat() if dto.created_at else None,
        "updated_at": dto.updated_at.isoformat() if dto.updated_at else None,
    }


def serialize_budget_line_dto(dto):
    return {
        "id": str(dto.id),
        "event_id": str(dto.event_id),
        "category": dto.category,
        "description": dto.description,
        "estimated_cost": str(dto.estimated_cost),
        "actual_cost": str(dto.actual_cost) if dto.actual_cost is not None else None,
        "currency": getattr(dto, "currency", "") or None,
        "notes": dto.notes,
        "created_at": getattr(dto, "created_at", None).isoformat()
        if getattr(dto, "created_at", None)
        else None,
        "updated_at": getattr(dto, "updated_at", None).isoformat()
        if getattr(dto, "updated_at", None)
        else None,
    }


def serialize_guest_dto(dto: GuestEntryDTO):
    return {
        "id": str(dto.id),
        "event_id": str(dto.event_id),
        "full_name": dto.full_name,
        "email": dto.email,
        "phone": dto.phone,
        "rsvp_status": dto.rsvp_status,
        "dietary_restrictions": dto.dietary_restrictions,
        "plus_one": dto.plus_one,
        "table_assignment": dto.table_assignment,
        "notes": dto.notes,
        "created_at": getattr(dto, "created_at", None).isoformat()
        if getattr(dto, "created_at", None)
        else None,
        "updated_at": getattr(dto, "updated_at", None).isoformat()
        if getattr(dto, "updated_at", None)
        else None,
    }


def serialize_timeline_block_dto(dto):
    return {
        "id": str(dto.id),
        "event_id": str(dto.event_id),
        "title": dto.title,
        "start_time": dto.start_time.isoformat(),
        "end_time": dto.end_time.isoformat(),
        "description": dto.description,
        "location": dto.location,
        "order": dto.order,
        "created_at": getattr(dto, "created_at", None).isoformat()
        if getattr(dto, "created_at", None)
        else None,
        "updated_at": getattr(dto, "updated_at", None).isoformat()
        if getattr(dto, "updated_at", None)
        else None,
    }


def serialize_event_vendor_assignment(assignment: EventVendorAssignment):
    return {
        "id": str(assignment.id),
        "event_id": str(assignment.event_id),
        "vendor_id": str(assignment.vendor_id),
        "business_name": assignment.vendor.business_name,
        "vendor_name": assignment.vendor.business_name,
        "category": assignment.vendor.category,
        "service_area": assignment.vendor.service_area,
        "status": assignment.status,
        "notes": assignment.notes,
        "created_at": assignment.created_at.isoformat()
        if assignment.created_at
        else None,
        "updated_at": assignment.updated_at.isoformat()
        if assignment.updated_at
        else None,
    }


class DashboardSummaryView(APIView):
    """Planner dashboard summary — no event ownership check needed."""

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


def serialize_dashboard_summary_dto(dto: DashboardSummaryDTO):
    vendors_counts = _vendors_counts_for_events([e.id for e in dto.upcoming_events])
    return {
        "active_events_count": dto.active_events_count,
        "open_tasks_count": dto.open_tasks_count,
        "budget_usage_percent": dto.budget_usage_percent,
        "vendors_linked_count": dto.vendors_linked_count,
        "upcoming_events": [
            serialize_event_dto(e, vendors_counts) for e in dto.upcoming_events
        ],
        "recent_tasks": [serialize_checklist_item_dto(t) for t in dto.recent_tasks],
    }
