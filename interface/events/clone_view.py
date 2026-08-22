"""Clone / duplicate an event with all settings, checklists, budget, guests,
timeline blocks, and workspace structure.

POST /events/<event_id>/clone/
Body (optional): { "name": "My New Event", "event_date": "2027-06-15" }

The clone:
- Copies event settings (type, venue, expected guests, budget, currency, country)
- Copies checklists and their items (status reset to pending)
- Copies budget lines (actual_cost cleared)
- Copies guests (rsvp_status reset to pending)
- Copies timeline blocks
- Re-generates the workspace from the same template (if applicable)
- Does NOT copy: collaborators, vendor assignments, activity logs
"""

from __future__ import annotations

import logging

from django.db import transaction
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from interface.common.permissions import IsPlanner
from interface.events.models import (
    BudgetLine,
    Checklist,
    ChecklistItem,
    Event,
    EventActivityLog,
    GuestEntry,
    TimelineBlock,
)

logger = logging.getLogger(__name__)


class EventCloneView(APIView):
    """Clone an existing event into a new draft event."""

    permission_classes = [IsAuthenticated, IsPlanner]  # noqa: RUF012

    def post(self, request, event_id):
        try:
            source = Event.objects.get(id=event_id, is_deleted=False)
        except Event.DoesNotExist:
            return Response({"error": "Not found"}, status=status.HTTP_404_NOT_FOUND)

        # Only the owner or a co_planner can clone.
        if str(source.planner_id) != str(request.user.id):
            return Response(
                {"error": "Only the event owner can clone this event."},
                status=status.HTTP_403_FORBIDDEN,
            )

        # Optional overrides from request body.
        new_name = request.data.get("name", f"{source.name} (Copy)")
        new_date_str = request.data.get("event_date")

        import datetime

        new_date = source.event_date
        if new_date_str:
            try:
                new_date = datetime.date.fromisoformat(new_date_str)
            except (ValueError, TypeError):
                return Response(
                    {"event_date": ["Invalid date format. Use YYYY-MM-DD."]},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        with transaction.atomic():
            # 1. Clone the event itself.
            new_event = Event.objects.create(
                planner=request.user,
                name=new_name[:200],
                event_type=source.event_type,
                event_date=new_date,
                venue=source.venue,
                expected_guests=source.expected_guests,
                total_budget=source.total_budget,
                currency=source.currency,
                country=source.country,
                status=Event.Status.DRAFT,
            )

            # 2. Clone checklists and items.
            source_lists = Checklist.objects.filter(event=source)
            for cl in source_lists:
                new_list = Checklist.objects.create(
                    event=new_event,
                    name=cl.name,
                )
                items = ChecklistItem.objects.filter(checklist=cl).order_by("order")
                ChecklistItem.objects.bulk_create(
                    [
                        ChecklistItem(
                            checklist=new_list,
                            description=item.description,
                            status=ChecklistItem.Status.PENDING,
                            due_date=None,
                            assigned_to=item.assigned_to,
                            order=item.order,
                        )
                        for item in items
                    ]
                )

            # 3. Clone budget lines (clear actual costs).
            budget_lines = BudgetLine.objects.filter(event=source)
            BudgetLine.objects.bulk_create(
                [
                    BudgetLine(
                        event=new_event,
                        category=bl.category,
                        description=bl.description,
                        estimated_cost=bl.estimated_cost,
                        actual_cost=None,
                        currency=bl.currency,
                        notes=bl.notes,
                    )
                    for bl in budget_lines
                ]
            )

            # 4. Clone guests (reset RSVP status).
            guests = GuestEntry.objects.filter(event=source)
            GuestEntry.objects.bulk_create(
                [
                    GuestEntry(
                        event=new_event,
                        full_name=g.full_name,
                        email=g.email,
                        phone=g.phone,
                        rsvp_status=GuestEntry.RSVPStatus.PENDING,
                        dietary_restrictions=g.dietary_restrictions,
                        plus_one=g.plus_one,
                        table_assignment=None,
                        notes=g.notes,
                    )
                    for g in guests
                ]
            )

            # 5. Clone timeline blocks (shift to new event date).

            date_delta = new_date - source.event_date
            blocks = TimelineBlock.objects.filter(event=source).order_by("order")
            TimelineBlock.objects.bulk_create(
                [
                    TimelineBlock(
                        event=new_event,
                        title=blk.title,
                        start_time=blk.start_time + date_delta,
                        end_time=blk.end_time + date_delta,
                        description=blk.description,
                        location=blk.location,
                        order=blk.order,
                    )
                    for blk in blocks
                ]
            )

            # 6. Generate workspace from template (if applicable).
            from interface.events.workspace_service import generate_event_workspace
            from interface.events.workspace_template_registry import registry

            if registry.has_generator(new_event.event_type, new_event.country):
                try:
                    generate_event_workspace(new_event)
                except Exception:
                    logger.warning(
                        "clone_workspace_generation_failed",
                        extra={"new_event_id": str(new_event.id)},
                        exc_info=True,
                    )

            # 7. Log the activity.
            EventActivityLog.objects.create(
                event=new_event,
                actor=request.user,
                actor_email=request.user.email,
                action="event_cloned",
                entity_type="event",
                entity_id=new_event.id,
                details={
                    "source_event_id": str(source.id),
                    "source_event_name": source.name,
                },
            )

        from interface.events.dto_serializers import (
            _vendors_counts_for_events,
            serialize_event_dto,
        )

        vendors_counts = _vendors_counts_for_events([new_event.id])
        return Response(
            serialize_event_dto(new_event, vendors_counts),
            status=status.HTTP_201_CREATED,
        )
