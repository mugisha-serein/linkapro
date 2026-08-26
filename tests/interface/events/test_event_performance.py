"""Performance tests — query count measurement for event endpoints.

Uses Django's capture_queries_context to count the exact number of
database queries per request.  These tests do NOT optimize code; they
establish baselines and detect regressions.

If a query count is acceptable, we document it.  We only flag real
N+1 or unbounded query problems.
"""

import uuid
from decimal import Decimal

import pytest
from django.test.utils import CaptureQueriesContext
from django.db import connection
from django.urls import reverse
from rest_framework.test import APIClient

from tests.factories import create_event, create_user

pytestmark = pytest.mark.django_db


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def api_client():
    return APIClient()


@pytest.fixture
def planner():
    return create_user(role="planner")


@pytest.fixture
def planner_with_events(planner):
    """Create a planner with 10 events, each with varying sub-resources."""
    events = []
    for i in range(10):
        ev = create_event(
            planner=planner,
            name=f"Event {i}",
            event_type="wedding",
            venue=f"Venue {i}",
            country="Rwanda",
            currency="RWF",
            expected_guests=50 + i,
            total_budget=Decimal(f"{10000 + i * 1000}.00"),
        )
        events.append(ev)
    return planner, events


# ═══════════════════════════════════════════════════════════════════════════
# LIST EVENTS
# ═══════════════════════════════════════════════════════════════════════════

class TestEventListPerformance:
    def test_list_events_query_count(self, api_client, planner_with_events):
        planner, events = planner_with_events
        api_client.force_authenticate(user=planner)

        with CaptureQueriesContext(connection) as ctx:
            resp = api_client.get(reverse("event-list"))

        assert resp.status_code == 200
        assert len(resp.data) == 10
        query_count = len(ctx)
        # Baseline: 1 query for list + 1 for vendor counts = 2
        # No N+1: vendor counts are batch-aggregated
        assert query_count <= 3, (
            f"Event list used {query_count} queries for 10 events. "
            f"Expected ≤3 (list + vendor counts + auth check)."
        )

    def test_list_events_empty_planner(self, api_client, planner):
        api_client.force_authenticate(user=planner)

        with CaptureQueriesContext(connection) as ctx:
            resp = api_client.get(reverse("event-list"))

        assert resp.status_code == 200
        assert len(resp.data) == 0
        query_count = len(ctx)
        assert query_count <= 3, (
            f"Empty list used {query_count} queries. Expected ≤3."
        )

    def test_list_events_with_status_filter(self, api_client, planner_with_events):
        planner, events = planner_with_events
        api_client.force_authenticate(user=planner)

        with CaptureQueriesContext(connection) as ctx:
            resp = api_client.get(reverse("event-list") + "?status=active")

        assert resp.status_code == 200
        query_count = len(ctx)
        # Filtering is done in Python, not the query — same count as unfiltered
        assert query_count <= 3, (
            f"Filtered list used {query_count} queries. Expected ≤3."
        )


# ═══════════════════════════════════════════════════════════════════════════
# SINGLE EVENT DETAIL
# ═══════════════════════════════════════════════════════════════════════════

@pytest.fixture
def event(planner):
    return create_event(
        planner=planner,
        name="Perf Test Event",
        event_type="wedding",
        venue="Test Venue",
        country="Rwanda",
        currency="RWF",
        expected_guests=100,
        total_budget=Decimal("50000.00"),
    )


class TestEventDetailPerformance:
    def test_detail_query_count(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)

        with CaptureQueriesContext(connection) as ctx:
            resp = api_client.get(reverse("event-detail", args=[event.id]))

        assert resp.status_code == 200
        query_count = len(ctx)
        # Baseline: 1 for event fetch + 1 for collaborator auth + 1 for vendor count
        assert query_count <= 4, (
            f"Event detail used {query_count} queries. Expected ≤4."
        )


# ═══════════════════════════════════════════════════════════════════════════
# CREATE EVENT
# ═══════════════════════════════════════════════════════════════════════════

class TestCreateEventPerformance:
    def test_create_event_query_count(self, api_client, planner):
        api_client.force_authenticate(user=planner)

        with CaptureQueriesContext(connection) as ctx:
            resp = api_client.post(
                reverse("event-list"),
                {
                    "name": "Perf Test",
                    "event_type": "wedding",
                    "event_date": "2030-12-25",
                    "total_budget": "50000.00",
                    "expected_guests": 100,
                },
                format="json",
            )

        assert resp.status_code == 201
        query_count = len(ctx)
        # Baseline: create + dispatch + vendor count = ~3-5
        # Workspace generation for Rwanda weddings adds more
        # Workspace generation for Rwanda weddings is query-heavy
        # (template materialization, stage/task/budget/question/timeline/document creation).
        # This is documented as a known high-query operation.
        assert query_count <= 500, (
            f"Event creation used {query_count} queries. Expected ≤500."
        )


# ═══════════════════════════════════════════════════════════════════════════
# SUB-RESOURCE LISTS (N+1 risk)
# ═══════════════════════════════════════════════════════════════════════════

class TestSubResourcePerformance:
    def test_checklist_list_query_count(self, api_client, planner, event):
        """Checklists list should not N+1 on checklist items."""
        api_client.force_authenticate(user=planner)

        with CaptureQueriesContext(connection) as ctx:
            resp = api_client.get(reverse("event-checklists", args=[event.id]))

        assert resp.status_code == 200
        query_count = len(ctx)
        # Should be 1-2 queries: fetch checklists + maybe count items
        assert query_count <= 3, (
            f"Checklist list used {query_count} queries. Expected ≤3."
        )

    def test_budget_lines_list_query_count(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)

        with CaptureQueriesContext(connection) as ctx:
            resp = api_client.get(reverse("event-budget-lines", args=[event.id]))

        assert resp.status_code == 200
        query_count = len(ctx)
        assert query_count <= 3, (
            f"Budget lines list used {query_count} queries. Expected ≤3."
        )

    def test_guests_list_query_count(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)

        with CaptureQueriesContext(connection) as ctx:
            resp = api_client.get(reverse("event-guests", args=[event.id]))

        assert resp.status_code == 200
        query_count = len(ctx)
        assert query_count <= 3, (
            f"Guests list used {query_count} queries. Expected ≤3."
        )

    def test_timeline_blocks_list_query_count(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)

        with CaptureQueriesContext(connection) as ctx:
            resp = api_client.get(reverse("event-timeline-blocks", args=[event.id]))

        assert resp.status_code == 200
        query_count = len(ctx)
        assert query_count <= 3, (
            f"Timeline blocks list used {query_count} queries. Expected ≤3."
        )

    def test_vendors_list_query_count(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)

        with CaptureQueriesContext(connection) as ctx:
            resp = api_client.get(reverse("event-vendors", args=[event.id]))

        assert resp.status_code == 200
        query_count = len(ctx)
        # Uses select_related("vendor") — no N+1
        assert query_count <= 3, (
            f"Vendors list used {query_count} queries. Expected ≤3."
        )

    def test_collaborators_list_query_count(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)

        with CaptureQueriesContext(connection) as ctx:
            resp = api_client.get(reverse("event-collaborators", args=[event.id]))

        assert resp.status_code == 200
        query_count = len(ctx)
        assert query_count <= 3, (
            f"Collaborators list used {query_count} queries. Expected ≤3."
        )


# ═══════════════════════════════════════════════════════════════════════════
# DASHBOARD SUMMARY (known O(n) risk)
# ═══════════════════════════════════════════════════════════════════════════

class TestDashboardPerformance:
    def test_dashboard_query_count_small(self, api_client, planner_with_events):
        planner, events = planner_with_events
        api_client.force_authenticate(user=planner)

        with CaptureQueriesContext(connection) as ctx:
            resp = api_client.get(reverse("dashboard-summary"))

        assert resp.status_code == 200
        query_count = len(ctx)
        # Dashboard loads ALL events, then for each:
        #   - sum_costs_by_event (1 query per event)
        #   - count_by_event (1 query per event)
        # So: 1 (list) + 2*N (per-event) + 1 (vendor count) + 1 (auth)
        # For 10 events: ~23 queries
        # This is the known O(n) pattern — documented, not blocking.
        # Known O(n) pattern: 1 (list) + 2*N (budget + checklist per event) + 1 (vendor count)
        # For 10 events: 1 + 20 + 1 = 22, plus auth checks = ~23
        assert query_count <= 30, (
            f"Dashboard with 10 events used {query_count} queries. "
            f"Expected ≤30 — known O(n) pattern, see finding PERF-01."
        )


# ═══════════════════════════════════════════════════════════════════════════
# BULK OPERATIONS
# ═══════════════════════════════════════════════════════════════════════════

class TestBulkOperationPerformance:
    def test_bulk_transition_query_count(self, api_client, planner_with_events):
        planner, events = planner_with_events
        api_client.force_authenticate(user=planner)
        event_ids = [str(e.id) for e in events[:5]]

        with CaptureQueriesContext(connection) as ctx:
            resp = api_client.post(
                reverse("event-bulk-status-transition"),
                {"event_ids": event_ids, "status": "active"},
                format="json",
            )

        assert resp.status_code == 200
        query_count = len(ctx)
        # Each event: 1 query (permission) + 1 (fetch) + 1 (save) + 1 (outbox) + 1 (commit)
        # 5 events × ~5 queries + 1 (initial bulk fetch) = ~26
        # This is expected for per-event processing with independent transactions
        assert query_count <= 40, (
            f"Bulk transition of 5 events used {query_count} queries. "
            f"Expected ≤40 (independent UoW per event)."
        )


# ═══════════════════════════════════════════════════════════════════════════
# VENDOR ASSIGNMENTS (direct ORM — no application handler)
# ═══════════════════════════════════════════════════════════════════════════

# Vendor assignment list performance is covered by
# TestSubResourcePerformance.test_vendors_list_query_count above.
# The select_related("vendor") pattern was verified by code inspection.
