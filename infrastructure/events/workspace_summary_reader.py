"""Infrastructure implementation of WorkspaceSummaryReadPort.

Performs the ORM aggregation that was previously in Interface views.
The Application layer only knows about the port — never about Django ORM.
"""

from __future__ import annotations

import uuid
from decimal import Decimal

from django.db.models import Count, Q, Sum

from application.events.shared.ports import (
    ActivityEntryData,
    BudgetSummaryData,
    StageSummaryData,
    TaskSummaryData,
    UpcomingTaskData,
    VendorSummaryData,
    WorkspaceSummaryData,
)


class DjangoWorkspaceSummaryReader:
    """Read aggregated workspace summary data from the database.

    Implements ``application.events.shared.ports.WorkspaceSummaryReadPort``.
    Uses ``infrastructure.events.models`` — never ``interface.events.models``.
    """

    def get_workspace_summary(self, event_id: uuid.UUID) -> WorkspaceSummaryData | None:
        from infrastructure.events.models import (
            Event as DjangoEvent,
            EventTask,
            EventVendorRequirement,
        )

        try:
            event = DjangoEvent.objects.get(id=event_id)
        except DjangoEvent.DoesNotExist:
            return None

        # Aggregate stages with task counts (single query).
        stages_qs = event.workspace_stages.annotate(
            tasks_count=Count("tasks"),
            completed_tasks_count=Count(
                "tasks", filter=Q(tasks__status=EventTask.Status.COMPLETED)
            ),
        ).order_by("order", "id")

        stages = [
            StageSummaryData(
                id=s.id,
                name=s.name,
                slug=s.slug,
                description=s.description,
                status=s.status,
                order=s.order,
                version=s.version,
                tasks_count=s.tasks_count,
                completed_tasks_count=s.completed_tasks_count,
            )
            for s in stages_qs
        ]

        # Budget aggregation (single query).
        budget = event.workspace_budget_items.aggregate(
            estimated=Sum("estimated_cost"), actual=Sum("actual_cost")
        )

        # Task counts (single query).
        task_counts = event.workspace_tasks.aggregate(
            total=Count("id"),
            completed=Count("id", filter=Q(status=EventTask.Status.COMPLETED)),
        )
        total_tasks = task_counts["total"] or 0
        completed_tasks = task_counts["completed"] or 0

        # Vendor summary (single query).
        vendor_total = event.workspace_vendor_requirements.count()
        vendor_booked = event.workspace_vendor_requirements.filter(
            status=EventVendorRequirement.Status.BOOKED
        ).count()

        # Upcoming tasks (single query with select_related).
        upcoming_qs = (
            event.workspace_tasks.exclude(status=EventTask.Status.COMPLETED)
            .select_related("stage")
            [:8]
        )
        upcoming_tasks = [
            UpcomingTaskData(
                id=t.id,
                stage_id=t.stage_id,
                stage_name=t.stage.name if t.stage else "",
                title=t.title,
                status=t.status,
                due_date=t.due_date,
                assigned_to=t.assigned_to or None,
                order=t.order,
                version=t.version,
            )
            for t in upcoming_qs
        ]

        # Recent activity (single query with select_related).
        activity_qs = event.workspace_activity.select_related("actor")[:10]
        recent_activity = [
            ActivityEntryData(
                id=item.id,
                action=item.action,
                entity_type=item.entity_type,
                entity_id=item.entity_id,
                details=item.details or {},
                actor_name=(
                    " ".join(
                        filter(None, (item.actor.first_name, item.actor.last_name))
                    ).strip()
                    if item.actor
                    else None
                ),
                created_at=item.created_at.isoformat(),
            )
            for item in activity_qs
        ]

        # Calculate progress.
        progress_percent = (
            round((completed_tasks / total_tasks) * 100, 1) if total_tasks else 0
        )

        return WorkspaceSummaryData(
            event_id=event.id,
            event_name=event.name,
            event_type=event.event_type,
            event_date=event.event_date.isoformat(),
            venue=event.venue,
            country=event.country,
            expected_guests=event.expected_guests,
            total_budget=str(event.total_budget),
            progress_percent=progress_percent,
            task_summary=TaskSummaryData(
                total=total_tasks,
                completed=completed_tasks,
            ),
            budget_summary=BudgetSummaryData(
                estimated=str(budget["estimated"] or Decimal(0)),
                actual=str(budget["actual"] or Decimal(0)),
            ),
            vendor_summary=VendorSummaryData(
                total=vendor_total,
                booked=vendor_booked,
            ),
            stages=stages,
            upcoming_tasks=upcoming_tasks,
            recent_activity=recent_activity,
        )
