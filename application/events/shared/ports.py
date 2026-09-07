"""Application-layer ports for technical capabilities.

The Application layer depends on these abstractions — never on Interface
code or Infrastructure models.  Infrastructure provides concrete
implementations.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Protocol


class WorkspaceGenerationPort(Protocol):
    """Generate workspace stages/tasks/budget from an event template.

    Implementations live in the Infrastructure layer and may access the
database, template registry, and any other technical details.  The
Application layer only knows about this port.
    """

    def generate_for_event(self, event_id: uuid.UUID) -> None:
        """Generate workspace records for *event_id* if a template exists.

        Raises an exception if generation fails — callers must NOT
silently swallow errors.
        """
        ...

    def check_upgrade(self, event_id: uuid.UUID) -> dict:
        """Check whether a template upgrade is available for *event_id*.

        Returns a dict with:
          - upgrade_available: bool
          - current_version: int
          - latest_version: int
          - template_name: str
          - changes: list of human-readable change descriptions
        """
        ...

    def migrate_to_latest(self, event_id: uuid.UUID) -> dict:
        """Migrate an event workspace to the latest template version.

        Returns a summary dict with migration results.
        Raises an exception if migration fails.
        """
        ...


class ActivityLogPort(Protocol):
    """Record an activity log entry for an event mutation.

    Implementations live in the Infrastructure layer and persist to the
database.  The Application layer only knows about this port — it must
never import Infrastructure models directly.
    """

    def log(
        self,
        *,
        event_id: uuid.UUID,
        actor_id: uuid.UUID | None,
        action: str,
        entity_type: str = "event",
        entity_id: uuid.UUID | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        """Persist an activity log entry.

        Raises an exception on persistence failure — callers must NOT
silently swallow errors.
        """
        ...


# ── Read-model data containers ──────────────────────────────────────
# Lightweight data holders that carry raw data from Infrastructure to
# Application.  They are NOT domain entities and NOT Django models.
# Application mappers convert them into vendor-safe DTOs.


@dataclass(frozen=True)
class VendorEventData:
    """Raw event data for vendor-safe DTO mapping.

    Returned by the VendorEventReadPort.  Contains the fields needed
to build a VendorEventDTO.
    """

    id: uuid.UUID
    name: str
    event_type: str
    event_date: date
    venue: str | None
    expected_guests: int
    status: str
    country: str
    currency: str


@dataclass(frozen=True)
class VendorTimelineBlockData:
    """Raw timeline data for vendor-safe DTO mapping.

    Returned by the VendorTimelineReadPort.  Contains the fields needed
to build a VendorTimelineBlockDTO.
    """

    id: uuid.UUID
    title: str
    start_time: datetime
    end_time: datetime
    description: str
    location: str
    order: int


# ── Vendor read ports ───────────────────────────────────────────────
# Application uses these to retrieve vendor-safe data.  The ports
# return plain data containers — never Django models or querysets.
# Authorization is the Application handler's responsibility.


class VendorEventReadPort(Protocol):
    """Read vendor-safe event details from the database.

    Implementations live in Infrastructure and access the ORM.
The Application layer only knows about this port.
    """

    def get_vendor_visible_event(
        self, event_id: uuid.UUID
    ) -> VendorEventData | None:
        """Return raw event data for *event_id*, or None if not found.

        This does NOT perform authorization — the caller must verify
the actor's vendor relationship before calling.
        """
        ...


class VendorTimelineReadPort(Protocol):
    """Read vendor-safe timeline blocks from the database.

    Implementations live in Infrastructure and access the ORM.
The Application layer only knows about this port.
    """

    def get_vendor_visible_timeline(
        self, event_id: uuid.UUID
    ) -> list[VendorTimelineBlockData]:
        """Return raw timeline data for *event_id*.

        Returns an empty list if no blocks exist.  Does NOT perform
authorization — the caller must verify the actor's vendor relationship.
        """
        ...


# ── Workspace summary read port ────────────────────────────────────
# The workspace summary aggregates data from multiple workspace entity
# types.  The Application layer defines the DTO and port; Infrastructure
# provides the ORM-based implementation.


@dataclass(frozen=True)
class StageSummaryData:
    """Aggregated stage data for workspace summary."""
    id: uuid.UUID
    name: str
    slug: str
    description: str
    status: str
    order: int
    version: int
    tasks_count: int
    completed_tasks_count: int


@dataclass(frozen=True)
class TaskSummaryData:
    """Task summary counts."""
    total: int
    completed: int


@dataclass(frozen=True)
class BudgetSummaryData:
    """Budget summary totals."""
    estimated: str
    actual: str


@dataclass(frozen=True)
class VendorSummaryData:
    """Vendor requirement summary counts."""
    total: int
    booked: int


@dataclass(frozen=True)
class UpcomingTaskData:
    """Lightweight task data for upcoming tasks display."""
    id: uuid.UUID
    stage_id: uuid.UUID
    stage_name: str
    title: str
    status: str
    due_date: date | None
    assigned_to: str | None
    order: int
    version: int


@dataclass(frozen=True)
class ActivityEntryData:
    """Lightweight activity log entry for display."""
    id: uuid.UUID
    action: str
    entity_type: str
    entity_id: uuid.UUID | None
    details: dict[str, Any]
    actor_name: str | None
    created_at: str


@dataclass(frozen=True)
class WorkspaceSummaryData:
    """Complete workspace summary data container.

    Returned by the WorkspaceSummaryReadPort.  The Application layer
    uses this to build the final API response without touching the ORM.
    """
    event_id: uuid.UUID
    event_name: str
    event_type: str
    event_date: str
    venue: str | None
    country: str
    expected_guests: int
    total_budget: str
    progress_percent: float
    task_summary: TaskSummaryData
    budget_summary: BudgetSummaryData
    vendor_summary: VendorSummaryData
    stages: list[StageSummaryData]
    upcoming_tasks: list[UpcomingTaskData]
    recent_activity: list[ActivityEntryData]


class WorkspaceSummaryReadPort(Protocol):
    """Read aggregated workspace summary data.

    Implementations live in Infrastructure and perform the ORM aggregation.
    The Application layer only knows about this port.
    """

    def get_workspace_summary(
        self, event_id: uuid.UUID
    ) -> WorkspaceSummaryData | None:
        """Return aggregated workspace summary for *event_id*.

        Returns None if the event is not found.
        Does NOT perform authorization — the caller must verify ownership.
        """
        ...


# ── Activity read port ─────────────────────────────────────────────
# Activity log reads go through this port so Interface never touches
# EventActivityLog directly.


class ActivityReadPort(Protocol):
    """Read activity log entries for an event.

    Implementations live in Infrastructure and access the ORM.
    The Application layer only knows about this port.
    """

    def get_recent_activity(
        self, event_id: uuid.UUID, *, limit: int = 100
    ) -> list[ActivityEntryData]:
        """Return recent activity log entries for *event_id*.

        Returns an empty list if no entries exist.
        Does NOT perform authorization — the caller must verify ownership.
        """
        ...


# ── Vendor recommendation read port ────────────────────────────────
# Vendor recommendation queries go through this port so Interface
# never touches VendorProfile/ServicePackage directly.


@dataclass(frozen=True)
class VendorRecommendationData:
    """A single vendor recommendation with score breakdown."""
    vendor_id: uuid.UUID
    business_name: str
    category: str
    service_area: str
    starting_price: str | None
    currency: str
    score: float
    score_breakdown: dict[str, float]


@dataclass(frozen=True)
class VendorRecommendationResult:
    """Complete vendor recommendation result."""
    count: int
    results: list[VendorRecommendationData]


class VendorRecommendationReadPort(Protocol):
    """Read vendor recommendations for a workspace requirement.

    Implementations live in Infrastructure and access the ORM.
    The Application layer only knows about this port.
    """

    def get_recommendations(
        self,
        event_id: uuid.UUID,
        *,
        category: str | None = None,
        requirement_id: uuid.UUID | None = None,
    ) -> VendorRecommendationResult:
        """Return vendor recommendations for *event_id*.

        Does NOT perform authorization — the caller must verify ownership.
        """
        ...
