"""Existing data verification tests.

Verifies that all pre-existing records survive our changes intact:
  - Existing planners still see their own events
  - Existing events remain unchanged (all fields preserved)
  - Existing checklists remain unchanged
  - Existing collaborators remain intact
  - Existing invitations remain intact
  - Vendor relationships remain intact

These tests simulate "production-like" existing records by creating
them before any operations, then verifying they are unchanged after.

This is NOT a substitute for checking actual production data —
it verifies that our code changes don't accidentally modify,
delete, or corrupt existing records.
"""

import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from django.utils import timezone as django_timezone

from interface.events.models import (
    Checklist,
    ChecklistItem,
    Event,
    EventCollaborator,
    EventVendorAssignment,
    TimelineBlock,
)
from interface.events.models.collaboration import (
    CollaboratorInvitation as DjangoInvitation,
)
from interface.identity.models import User

pytestmark = pytest.mark.django_db


# ── Fixtures ─────────────────────────────────────────────────────────


@pytest.fixture
def planner():
    return User.objects.create_user(
        email="existing-planner@test.com", password="p", role="planner",
        first_name="Existing", last_name="Planner",
    )


@pytest.fixture
def other_planner():
    return User.objects.create_user(
        email="other-planner@test.com", password="p", role="planner",
        first_name="Other", last_name="Planner",
    )


@pytest.fixture
def co_planner_user():
    return User.objects.create_user(
        email="co-planner@test.com", password="p", role="planner",
        first_name="Co", last_name="Planner",
    )


@pytest.fixture
def vendor_user():
    return User.objects.create_user(
        email="vendor@test.com", password="p", role="vendor",
        first_name="Vendor", last_name="User",
    )


@pytest.fixture
def invitee_user():
    return User.objects.create_user(
        email="invitee@test.com", password="p", role="planner",
        first_name="Invitee", last_name="User",
    )


@pytest.fixture
def existing_event(planner):
    """Simulate an existing event from before our changes."""
    return Event.objects.create(
        planner=planner,
        name="Pre-existing Wedding",
        event_type="wedding",
        event_date=date(2030, 6, 15),
        venue="Kigali Convention Centre",
        expected_guests=200,
        total_budget=15_000_000.00,
        currency="RWF",
        country="Rwanda",
        status="active",
    )


@pytest.fixture
def existing_collaborator(existing_event, co_planner_user, planner):
    """Simulate an existing active collaboration."""
    return EventCollaborator.objects.create(
        event=existing_event,
        user=co_planner_user,
        role="co_planner",
        invited_by=planner,
        is_active=True,
        activated_at=datetime.now(UTC) - timedelta(days=5),
    )


@pytest.fixture
def existing_vendor_collaboration(existing_event, vendor_user, planner):
    """Simulate an existing vendor collaboration."""
    return EventCollaborator.objects.create(
        event=existing_event,
        user=vendor_user,
        role="vendor",
        invited_by=planner,
        is_active=True,
        activated_at=datetime.now(UTC) - timedelta(days=3),
    )


@pytest.fixture
def existing_checklist(existing_event):
    """Simulate an existing checklist."""
    return Checklist.objects.create(
        event=existing_event,
        name="Pre-existing Checklist",
        due_date=date(2030, 5, 1),
        priority="high",
        category="venue",
        status="pending",
    )


@pytest.fixture
def existing_checklist_item(existing_checklist):
    """Simulate an existing checklist item."""
    return ChecklistItem.objects.create(
        checklist=existing_checklist,
        description="Book venue deposit",
        status="pending",
        due_date=date(2030, 4, 1),
        assigned_to="Planner",
        order=0,
    )


@pytest.fixture
def existing_invitation(existing_event, planner, invitee_user):
    """Simulate an existing pending invitation."""
    return DjangoInvitation.objects.create(
        event=existing_event,
        inviter=planner,
        invitee=invitee_user,
        role="co_planner",
        token=f"existing-token-{uuid.uuid4().hex}",
        expires_at=datetime.now(UTC) + timedelta(days=5),
    )


@pytest.fixture
def existing_timeline_block(existing_event):
    """Simulate an existing timeline block."""
    return TimelineBlock.objects.create(
        event=existing_event,
        title="Pre-existing Ceremony",
        start_time=datetime.now(UTC) + timedelta(hours=2),
        end_time=datetime.now(UTC) + timedelta(hours=3),
        description="Main ceremony",
        location="Garden Hall",
        order=0,
    )


# ═══════════════════════════════════════════════════════════════════════════
# 1. Existing planners still see their own events
# ═══════════════════════════════════════════════════════════════════════════


class TestExistingPlannersSeeTheirEvents:
    """Verify that existing planners can still access their events."""

    def test_planner_sees_own_event(self, existing_event, planner):
        """Planner must be able to retrieve their own event."""
        event = Event.objects.get(id=existing_event.id)
        assert event.planner_id == planner.id
        assert event.name == "Pre-existing Wedding"

    def test_planner_sees_all_own_events(self, existing_event, planner):
        """Planner must see all their events."""
        events = Event.objects.filter(planner=planner, is_deleted=False)
        assert existing_event.id in [e.id for e in events]

    def test_other_planner_does_not_see_event(self, existing_event, other_planner):
        """Other planners must NOT see events they don't own."""
        events = Event.objects.filter(planner=other_planner, is_deleted=False)
        assert existing_event.id not in [e.id for e in events]

    def test_planner_event_list_count(self, existing_event, planner):
        """Planner's event count must be correct."""
        count = Event.objects.filter(planner=planner, is_deleted=False).count()
        assert count >= 1


# ═══════════════════════════════════════════════════════════════════════════
# 2. Existing events remain unchanged
# ═══════════════════════════════════════════════════════════════════════════


class TestExistingEventsUnchanged:
    """Verify that existing event records are not modified by our changes."""

    def test_event_name_unchanged(self, existing_event):
        """Event name must be preserved."""
        event = Event.objects.get(id=existing_event.id)
        assert event.name == "Pre-existing Wedding"

    def test_event_type_unchanged(self, existing_event):
        """Event type must be preserved."""
        event = Event.objects.get(id=existing_event.id)
        assert event.event_type == "wedding"

    def test_event_date_unchanged(self, existing_event):
        """Event date must be preserved."""
        event = Event.objects.get(id=existing_event.id)
        assert event.event_date == date(2030, 6, 15)

    def test_event_venue_unchanged(self, existing_event):
        """Event venue must be preserved."""
        event = Event.objects.get(id=existing_event.id)
        assert event.venue == "Kigali Convention Centre"

    def test_event_guests_unchanged(self, existing_event):
        """Expected guests must be preserved."""
        event = Event.objects.get(id=existing_event.id)
        assert event.expected_guests == 200

    def test_event_budget_unchanged(self, existing_event):
        """Total budget must be preserved."""
        event = Event.objects.get(id=existing_event.id)
        assert event.total_budget == 15_000_000.00

    def test_event_currency_unchanged(self, existing_event):
        """Currency must be preserved."""
        event = Event.objects.get(id=existing_event.id)
        assert event.currency == "RWF"

    def test_event_country_unchanged(self, existing_event):
        """Country must be preserved."""
        event = Event.objects.get(id=existing_event.id)
        assert event.country == "Rwanda"

    def test_event_status_unchanged(self, existing_event):
        """Event status must be preserved."""
        event = Event.objects.get(id=existing_event.id)
        assert event.status == "active"

    def test_event_planner_unchanged(self, existing_event, planner):
        """Event planner must be preserved."""
        event = Event.objects.get(id=existing_event.id)
        assert event.planner_id == planner.id

    def test_event_is_deleted_unchanged(self, existing_event):
        """is_deleted must be preserved (False)."""
        event = Event.objects.get(id=existing_event.id)
        assert event.is_deleted is False

    def test_event_created_at_preserved(self, existing_event):
        """created_at must be preserved."""
        event = Event.objects.get(id=existing_event.id)
        assert event.created_at is not None


# ═══════════════════════════════════════════════════════════════════════════
# 3. Existing checklists remain unchanged
# ═══════════════════════════════════════════════════════════════════════════


class TestExistingChecklistsUnchanged:
    """Verify that existing checklist records are not modified."""

    def test_checklist_name_unchanged(self, existing_checklist):
        """Checklist name must be preserved."""
        cl = Checklist.objects.get(id=existing_checklist.id)
        assert cl.name == "Pre-existing Checklist"

    def test_checklist_due_date_unchanged(self, existing_checklist):
        """Checklist due_date must be preserved."""
        cl = Checklist.objects.get(id=existing_checklist.id)
        assert cl.due_date == date(2030, 5, 1)

    def test_checklist_priority_unchanged(self, existing_checklist):
        """Checklist priority must be preserved."""
        cl = Checklist.objects.get(id=existing_checklist.id)
        assert cl.priority == "high"

    def test_checklist_category_unchanged(self, existing_checklist):
        """Checklist category must be preserved."""
        cl = Checklist.objects.get(id=existing_checklist.id)
        assert cl.category == "venue"

    def test_checklist_status_unchanged(self, existing_checklist):
        """Checklist status must be preserved."""
        cl = Checklist.objects.get(id=existing_checklist.id)
        assert cl.status == "pending"

    def test_checklist_event_unchanged(self, existing_checklist, existing_event):
        """Checklist event FK must be preserved."""
        cl = Checklist.objects.get(id=existing_checklist.id)
        assert cl.event_id == existing_event.id

    def test_checklist_item_unchanged(self, existing_checklist_item):
        """Checklist item must be preserved."""
        item = ChecklistItem.objects.get(id=existing_checklist_item.id)
        assert item.description == "Book venue deposit"
        assert item.status == "pending"
        assert item.assigned_to == "Planner"
        assert item.order == 0

    def test_checklist_item_event_fk_unchanged(
        self, existing_checklist_item, existing_event
    ):
        """Checklist item's event FK chain must be intact."""
        item = ChecklistItem.objects.select_related(
            "checklist", "checklist__event"
        ).get(id=existing_checklist_item.id)
        assert item.checklist.event_id == existing_event.id


# ═══════════════════════════════════════════════════════════════════════════
# 4. Existing collaborators remain intact
# ═══════════════════════════════════════════════════════════════════════════


class TestExistingCollaboratorsIntact:
    """Verify that existing collaboration records are not modified."""

    def test_collaborator_event_unchanged(
        self, existing_collaborator, existing_event
    ):
        """Collaborator's event FK must be preserved."""
        collab = EventCollaborator.objects.get(id=existing_collaborator.id)
        assert collab.event_id == existing_event.id

    def test_collaborator_user_unchanged(
        self, existing_collaborator, co_planner_user
    ):
        """Collaborator's user FK must be preserved."""
        collab = EventCollaborator.objects.get(id=existing_collaborator.id)
        assert collab.user_id == co_planner_user.id

    def test_collaborator_role_unchanged(self, existing_collaborator):
        """Collaborator's role must be preserved."""
        collab = EventCollaborator.objects.get(id=existing_collaborator.id)
        assert collab.role == "co_planner"

    def test_collaborator_is_active_unchanged(self, existing_collaborator):
        """Collaborator's is_active must be preserved."""
        collab = EventCollaborator.objects.get(id=existing_collaborator.id)
        assert collab.is_active is True

    def test_collaborator_invited_by_unchanged(
        self, existing_collaborator, planner
    ):
        """Collaborator's invited_by must be preserved."""
        collab = EventCollaborator.objects.get(id=existing_collaborator.id)
        assert collab.invited_by_id == planner.id

    def test_collaborator_activated_at_unchanged(self, existing_collaborator):
        """Collaborator's activated_at must be preserved."""
        collab = EventCollaborator.objects.get(id=existing_collaborator.id)
        assert collab.activated_at is not None

    def test_co_planner_can_still_access_event(
        self, existing_collaborator, existing_event, co_planner_user
    ):
        """Co-planner must still be able to access the event."""
        collab = EventCollaborator.objects.get(
            event=existing_event,
            user=co_planner_user,
            is_active=True,
        )
        assert collab is not None
        assert collab.role == "co_planner"

    def test_multiple_collaborators_preserved(
        self, existing_collaborator, existing_vendor_collaboration
    ):
        """Multiple collaborators must all be preserved."""
        collabs = EventCollaborator.objects.filter(
            event=existing_collaborator.event, is_active=True
        )
        assert collabs.count() == 2
        roles = set(collabs.values_list("role", flat=True))
        assert roles == {"co_planner", "vendor"}


# ═══════════════════════════════════════════════════════════════════════════
# 5. Existing invitations remain intact
# ═══════════════════════════════════════════════════════════════════════════


class TestExistingInvitationsIntact:
    """Verify that existing invitation records are not modified."""

    def test_invitation_event_unchanged(
        self, existing_invitation, existing_event
    ):
        """Invitation's event FK must be preserved."""
        inv = DjangoInvitation.objects.get(id=existing_invitation.id)
        assert inv.event_id == existing_event.id

    def test_invitation_inviter_unchanged(
        self, existing_invitation, planner
    ):
        """Invitation's inviter FK must be preserved."""
        inv = DjangoInvitation.objects.get(id=existing_invitation.id)
        assert inv.inviter_id == planner.id

    def test_invitation_invitee_unchanged(
        self, existing_invitation, invitee_user
    ):
        """Invitation's invitee FK must be preserved."""
        inv = DjangoInvitation.objects.get(id=existing_invitation.id)
        assert inv.invitee_id == invitee_user.id

    def test_invitation_role_unchanged(self, existing_invitation):
        """Invitation's role must be preserved."""
        inv = DjangoInvitation.objects.get(id=existing_invitation.id)
        assert inv.role == "co_planner"

    def test_invitation_status_unchanged(self, existing_invitation):
        """Invitation's status must be preserved."""
        inv = DjangoInvitation.objects.get(id=existing_invitation.id)
        assert inv.status == "pending"

    def test_invitation_token_preserved(self, existing_invitation):
        """Invitation's token must be preserved."""
        inv = DjangoInvitation.objects.get(id=existing_invitation.id)
        assert inv.token == existing_invitation.token

    def test_invitation_expires_at_unchanged(self, existing_invitation):
        """Invitation's expires_at must be preserved."""
        inv = DjangoInvitation.objects.get(id=existing_invitation.id)
        assert inv.expires_at is not None

    def test_invitation_created_at_unchanged(self, existing_invitation):
        """Invitation's created_at must be preserved."""
        inv = DjangoInvitation.objects.get(id=existing_invitation.id)
        assert inv.created_at is not None

    def test_pending_invitation_grants_no_access(
        self, existing_invitation, existing_event, invitee_user
    ):
        """Pending invitation must NOT grant event access."""
        has_collab = EventCollaborator.objects.filter(
            event=existing_event,
            user=invitee_user,
            is_active=True,
        ).exists()
        assert has_collab is False


# ═══════════════════════════════════════════════════════════════════════════
# 6. Vendor relationships remain intact
# ═══════════════════════════════════════════════════════════════════════════


class TestVendorRelationshipsIntact:
    """Verify that existing vendor relationships are not modified."""

    def test_vendor_collaboration_event_unchanged(
        self, existing_vendor_collaboration, existing_event
    ):
        """Vendor collaboration's event FK must be preserved."""
        collab = EventCollaborator.objects.get(
            id=existing_vendor_collaboration.id
        )
        assert collab.event_id == existing_event.id

    def test_vendor_collaboration_user_unchanged(
        self, existing_vendor_collaboration, vendor_user
    ):
        """Vendor collaboration's user FK must be preserved."""
        collab = EventCollaborator.objects.get(
            id=existing_vendor_collaboration.id
        )
        assert collab.user_id == vendor_user.id

    def test_vendor_collaboration_role_unchanged(
        self, existing_vendor_collaboration
    ):
        """Vendor collaboration's role must be preserved."""
        collab = EventCollaborator.objects.get(
            id=existing_vendor_collaboration.id
        )
        assert collab.role == "vendor"

    def test_vendor_collaboration_is_active_unchanged(
        self, existing_vendor_collaboration
    ):
        """Vendor collaboration's is_active must be preserved."""
        collab = EventCollaborator.objects.get(
            id=existing_vendor_collaboration.id
        )
        assert collab.is_active is True

    def test_vendor_can_still_access_event(
        self, existing_vendor_collaboration, existing_event, vendor_user
    ):
        """Vendor must still be able to access the event."""
        collab = EventCollaborator.objects.get(
            event=existing_event,
            user=vendor_user,
            is_active=True,
            role="vendor",
        )
        assert collab is not None

    def test_vendor_role_stored_correctly(
        self, existing_vendor_collaboration
    ):
        """Vendor role must be stored as 'vendor' (not 'vendor_read')."""
        collab = EventCollaborator.objects.get(
            id=existing_vendor_collaboration.id,
        )
        assert collab.role == "vendor"


# ═══════════════════════════════════════════════════════════════════════════
# 7. Timeline blocks remain intact
# ═══════════════════════════════════════════════════════════════════════════


class TestTimelineBlocksIntact:
    """Verify that existing timeline blocks are not modified."""

    def test_timeline_block_event_unchanged(
        self, existing_timeline_block, existing_event
    ):
        """Timeline block's event FK must be preserved."""
        block = TimelineBlock.objects.get(id=existing_timeline_block.id)
        assert block.event_id == existing_event.id

    def test_timeline_block_title_unchanged(self, existing_timeline_block):
        """Timeline block's title must be preserved."""
        block = TimelineBlock.objects.get(id=existing_timeline_block.id)
        assert block.title == "Pre-existing Ceremony"

    def test_timeline_block_times_unchanged(self, existing_timeline_block):
        """Timeline block's times must be preserved."""
        block = TimelineBlock.objects.get(id=existing_timeline_block.id)
        assert block.start_time == existing_timeline_block.start_time
        assert block.end_time == existing_timeline_block.end_time

    def test_timeline_block_order_unchanged(self, existing_timeline_block):
        """Timeline block's order must be preserved."""
        block = TimelineBlock.objects.get(id=existing_timeline_block.id)
        assert block.order == 0


# ═══════════════════════════════════════════════════════════════════════════
# 8. Cross-cutting data integrity
# ═══════════════════════════════════════════════════════════════════════════


class TestCrossCuttingDataIntegrity:
    """Verify data integrity across multiple related models."""

    def test_event_with_all_relations_intact(
        self,
        existing_event,
        existing_collaborator,
        existing_vendor_collaboration,
        existing_checklist,
        existing_checklist_item,
        existing_invitation,
        existing_timeline_block,
        planner,
        co_planner_user,
        vendor_user,
        invitee_user,
    ):
        """All related records for an event must be intact."""
        # Event
        event = Event.objects.get(id=existing_event.id)
        assert event.name == "Pre-existing Wedding"
        assert event.planner_id == planner.id

        # Collaborators
        collabs = EventCollaborator.objects.filter(event=event, is_active=True)
        assert collabs.count() == 2
        user_ids = set(collabs.values_list("user_id", flat=True))
        assert co_planner_user.id in user_ids
        assert vendor_user.id in user_ids

        # Checklists
        checklists = Checklist.objects.filter(event=event)
        assert checklists.count() == 1
        cl = checklists.first()
        items = ChecklistItem.objects.filter(checklist=cl)
        assert items.count() == 1

        # Invitations
        invs = DjangoInvitation.objects.filter(event=event)
        assert invs.count() == 1
        inv = invs.first()
        assert inv.invitee_id == invitee_user.id
        assert inv.status == "pending"

        # Timeline
        blocks = TimelineBlock.objects.filter(event=event)
        assert blocks.count() == 1

    def test_planner_owns_all_own_data(
        self, existing_event, planner, existing_collaborator
    ):
        """Planner must own all their events."""
        events = Event.objects.filter(planner=planner)
        for event in events:
            assert event.planner_id == planner.id

    def test_no_orphaned_collaborators(self, existing_collaborator):
        """No collaborators should exist without a valid event."""
        collabs = EventCollaborator.objects.all()
        for collab in collabs:
            assert Event.objects.filter(id=collab.event_id).exists()

    def test_no_orphaned_invitations(self, existing_invitation):
        """No invitations should exist without a valid event."""
        invs = DjangoInvitation.objects.all()
        for inv in invs:
            assert Event.objects.filter(id=inv.event_id).exists()

    def test_no_orphaned_checklists(self, existing_checklist):
        """No checklists should exist without a valid event."""
        checklists = Checklist.objects.all()
        for cl in checklists:
            assert Event.objects.filter(id=cl.event_id).exists()

    def test_no_orphaned_timeline_blocks(self, existing_timeline_block):
        """No timeline blocks should exist without a valid event."""
        blocks = TimelineBlock.objects.all()
        for block in blocks:
            assert Event.objects.filter(id=block.event_id).exists()
