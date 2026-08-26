"""Clone / duplicate an event with all settings, checklists, budget, guests,
timeline blocks, and workspace structure."""

from __future__ import annotations

import datetime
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
from interface.events.response_serializers import (
    _vendors_counts_for_events,
    serialize_event_dto,
)

logger = logging.getLogger(__name__)


class EventCloneView(APIView):
    permission_classes = [IsAuthenticated, IsPlanner]

    def post(self, request, event_id):
        try:
            source = Event.objects.get(id=event_id, is_deleted=False)
        except Event.DoesNotExist:
            return Response({"error": "Not found"}, status=status.HTTP_404_NOT_FOUND)

        if str(source.planner_id) != str(request.user.id):
            return Response(
                {"error": "Only the event owner can clone this event."},
                status=status.HTTP_403_FORBIDDEN,
            )

        new_name = request.data.get("name", f"{source.name} (Copy)")
        new_date_str = request.data.get("event_date")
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
                status=Event.Status.ACTIVE,
            )

            for cl in Checklist.objects.filter(event=source):
                new_list = Checklist.objects.create(event=new_event, name=cl.name)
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
                        for item in ChecklistItem.objects.filter(checklist=cl).order_by(
                            "order"
                        )
                    ]
                )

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
                    for bl in BudgetLine.objects.filter(event=source)
                ]
            )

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
                    for g in GuestEntry.objects.filter(event=source)
                ]
            )

            date_delta = new_date - source.event_date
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
                    for blk in TimelineBlock.objects.filter(event=source).order_by(
                        "order"
                    )
                ]
            )

            from ..workspace_service import generate_event_workspace
            from ..workspace_template_registry import registry

            if registry.has_generator(new_event.event_type, new_event.country):
                try:
                    generate_event_workspace(new_event)
                except Exception:
                    logger.warning(
                        "clone_workspace_generation_failed",
                        extra={"new_event_id": str(new_event.id)},
                        exc_info=True,
                    )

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

        vendors_counts = _vendors_counts_for_events([new_event.id])
        return Response(
            serialize_event_dto(new_event, vendors_counts),
            status=status.HTTP_201_CREATED,
        )
