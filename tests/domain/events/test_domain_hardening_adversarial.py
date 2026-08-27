"""Adversarial domain hardening tests.

Every test proves that a specific attack vector is blocked by the domain layer.
These tests MUST all pass. They represent invariant violations that must be
caught before any data is mutated.

Coverage:
- Domain event immutability (frozen dataclasses)
- RSVP enum bypass
- Blank name/description rejection
- BudgetLine identity immutability
- Collaborator state guards
- Invitation state machine gaps
- TimelineBlock blank title
- Money precision limits
- Workspace entity validation
"""

import copy
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest

from domain.events.collaboration.events import (
    CollaborationReactivated,
    CollaborationRemoved,
    CollaboratorRoleChanged,
)
from domain.events.collaboration.entity import (
    Collaborator,
    CollaboratorAlreadyActive,
    CollaboratorAlreadyRemoved,
    CannotModifyInactiveCollaborator,
)
from domain.events.collaboration.value_objects import CollaboratorRole

from domain.events.invitation.entity import GuestInvitation
from domain.events.invitation.errors import (
    InvitationAlreadySent,
    InvitationNotSent,
    InvalidRsvpToken,
)
from domain.events.invitation.events import (
    InvitationSent,
    InvitationBounced,
    ReminderSent,
    RsvpReceived,
)
from domain.events.invitation.value_objects import InvitationStatus, RsvpResponse

from domain.events.guests.entity import GuestEntry
from domain.events.guests.errors import InvalidGuestEntry
from domain.events.guests.value_objects import RSVPStatus

from domain.events.budget.entity import BudgetLine, UnauthorizedBudgetMutation
from domain.events.budget.errors import NegativeBudgetAmount
from domain.events.budget.value_objects import BudgetCategory

from domain.events.checklists.entity import Checklist
from domain.events.checklists.errors import InvalidChecklistItem

from domain.events.timeline.entity import TimelineBlock
from domain.events.timeline.errors import InvalidTimelineRange

from domain.events.shared.money import Money

from domain.events.event.entity import Event
from domain.events.event.value_objects import EventType

from domain.events.workspace.entity import (
    EventStage,
    EventTask,
    EventBudgetItem,
    EventVendorRequirement,
    EventTimelineItem,
    EventDocument,
)
from domain.events.workspace.errors import WorkspaceError


# ═══════════════════════════════════════════════════════════════════
# Domain Event Immutability
# ═══════════════════════════════════════════════════════════════════


def _now():
    return datetime.now(UTC)


def _uid():
    return uuid.uuid4()


class TestCollaboratorInvitedImmutability:
    def test_is_frozen(self):
        e = CollaborationReactivated(
            event_id=_uid(), user_id=_uid(), role="co_planner",
            invited_by_id=_uid(), collaboration_id=_uid(),
            occurred_at=_now(),
        )
        with pytest.raises(AttributeError):
            e.occurred_at = _now()

    def test_has_occurred_at(self):
        now = _now()
        e = CollaborationReactivated(
            event_id=_uid(), user_id=_uid(), role="co_planner",
            invited_by_id=_uid(), collaboration_id=_uid(),
            occurred_at=now,
        )
        assert e.occurred_at == now

    def test_copy_is_independent(self):
        e = CollaborationReactivated(
            event_id=_uid(), user_id=_uid(), role="co_planner",
            invited_by_id=_uid(), collaboration_id=_uid(),
            occurred_at=_now(),
        )
        c = copy.copy(e)
        assert c == e
        assert c is not e


class TestCollaboratorRemovedImmutability:
    def test_is_frozen(self):
        e = CollaborationRemoved(
            event_id=_uid(), user_id=_uid(), removed_by_id=_uid(),
            occurred_at=_now(),
        )
        with pytest.raises(AttributeError):
            e.event_id = _uid()


class TestCollaboratorRoleChangedImmutability:
    def test_is_frozen(self):
        e = CollaboratorRoleChanged(
            event_id=_uid(), user_id=_uid(), old_role="a", new_role="b",
            occurred_at=_now(),
        )
        with pytest.raises(AttributeError):
            e.new_role = "c"


class TestInvitationSentImmutability:
    def test_is_frozen(self):
        e = InvitationSent(
            guest_id=_uid(), event_id=_uid(), guest_email="a@b.com",
            occurred_at=_now(),
        )
        with pytest.raises(AttributeError):
            e.guest_email = "x"


class TestInvitationBouncedImmutability:
    def test_is_frozen(self):
        e = InvitationBounced(
            guest_id=_uid(), event_id=_uid(), guest_email="a@b.com",
            occurred_at=_now(),
        )
        with pytest.raises(AttributeError):
            e.guest_email = "x"


class TestReminderSentImmutability:
    def test_is_frozen(self):
        e = ReminderSent(
            guest_id=_uid(), event_id=_uid(), reminder_number=1,
            occurred_at=_now(),
        )
        with pytest.raises(AttributeError):
            e.reminder_number = 99


class TestRsvpReceivedImmutability:
    def test_is_frozen(self):
        e = RsvpReceived(
            guest_id=_uid(), event_id=_uid(), response="accepted",
            occurred_at=_now(),
        )
        with pytest.raises(AttributeError):
            e.response = "declined"


# ═══════════════════════════════════════════════════════════════════
# RSVP Enum Bypass
# ═══════════════════════════════════════════════════════════════════


class TestRsvpEnumBypass:
    """Raw strings/integers must not be accepted as RSVP status."""

    def _guest(self):
        return GuestEntry(id=_uid(), event_id=_uid(), full_name="Test Guest")

    def test_string_rejected(self):
        g = self._guest()
        with pytest.raises(InvalidGuestEntry, match="RSVPStatus"):
            g.update_rsvp("accepted")
        assert g.rsvp_status == RSVPStatus.PENDING

    def test_integer_rejected(self):
        g = self._guest()
        with pytest.raises(InvalidGuestEntry, match="RSVPStatus"):
            g.update_rsvp(1)
        assert g.rsvp_status == RSVPStatus.PENDING

    def test_none_rejected(self):
        g = self._guest()
        with pytest.raises(InvalidGuestEntry, match="RSVPStatus"):
            g.update_rsvp(None)
        assert g.rsvp_status == RSVPStatus.PENDING

    def test_boolean_rejected(self):
        g = self._guest()
        with pytest.raises(InvalidGuestEntry, match="RSVPStatus"):
            g.update_rsvp(True)
        assert g.rsvp_status == RSVPStatus.PENDING

    def test_valid_enum_accepted(self):
        g = self._guest()
        g.update_rsvp(RSVPStatus.DECLINED)
        assert g.rsvp_status == RSVPStatus.DECLINED

    def test_invalid_enum_value_rejected(self):
        g = self._guest()
        with pytest.raises((InvalidGuestEntry, ValueError)):
            g.update_rsvp(RSVPStatus("deleted"))

    def test_failed_update_preserves_original(self):
        g = self._guest()
        with pytest.raises(InvalidGuestEntry):
            g.update_rsvp("hacked")
        assert g.rsvp_status == RSVPStatus.PENDING


# ═══════════════════════════════════════════════════════════════════
# Blank Name/Description Rejection
# ═══════════════════════════════════════════════════════════════════


class TestBlankNameRejection:
    def test_checklist_blank_name(self):
        with pytest.raises(InvalidChecklistItem, match="must not be blank"):
            Checklist(id=_uid(), event_id=_uid(), name="", due_date=date(2030, 6, 1))

    def test_checklist_whitespace_name(self):
        with pytest.raises(InvalidChecklistItem, match="must not be blank"):
            Checklist(id=_uid(), event_id=_uid(), name="   ", due_date=date(2030, 6, 1))

    def test_checklist_rename_blank(self):
        c = Checklist(id=_uid(), event_id=_uid(), name="Valid", due_date=date(2030, 6, 1))
        with pytest.raises(InvalidChecklistItem, match="must not be blank"):
            c.rename("")
        assert c.name == "Valid"

    def test_timeline_blank_title(self):
        start = datetime(2025, 8, 1, 10, 0, 0, tzinfo=UTC)
        with pytest.raises(InvalidTimelineRange, match="title must not be blank"):
            TimelineBlock(
                id=_uid(), event_id=_uid(), title="",
                start_time=start, end_time=start + timedelta(hours=1),
            )

    def test_timeline_whitespace_title(self):
        start = datetime(2025, 8, 1, 10, 0, 0, tzinfo=UTC)
        with pytest.raises(InvalidTimelineRange, match="title must not be blank"):
            TimelineBlock(
                id=_uid(), event_id=_uid(), title="  ",
                start_time=start, end_time=start + timedelta(hours=1),
            )

    def test_budget_line_blank_description(self):
        with pytest.raises(NegativeBudgetAmount, match="must not be blank"):
            BudgetLine(
                id=_uid(), event_id=_uid(), category=BudgetCategory.OTHER,
                description="", estimated_cost=100.0,
            )

    def test_budget_line_whitespace_description(self):
        with pytest.raises(NegativeBudgetAmount, match="must not be blank"):
            BudgetLine(
                id=_uid(), event_id=_uid(), category=BudgetCategory.OTHER,
                description="   ", estimated_cost=100.0,
            )


# ═══════════════════════════════════════════════════════════════════
# BudgetLine Identity Immutability
# ═══════════════════════════════════════════════════════════════════


class TestBudgetLineIdentityImmutability:
    def _line(self):
        return BudgetLine(
            id=_uid(), event_id=_uid(), category=BudgetCategory.VENUE,
            description="Venue", estimated_cost=1000.0,
        )

    def test_id_immutable(self):
        line = self._line()
        orig = line.id
        with pytest.raises(UnauthorizedBudgetMutation):
            line.id = _uid()
        assert line.id == orig

    def test_event_id_immutable(self):
        line = self._line()
        orig = line.event_id
        with pytest.raises(UnauthorizedBudgetMutation):
            line.event_id = _uid()
        assert line.event_id == orig

    def test_id_immutable_to_same(self):
        line = self._line()
        with pytest.raises(UnauthorizedBudgetMutation):
            line.id = line.id

    def test_event_id_immutable_to_same(self):
        line = self._line()
        with pytest.raises(UnauthorizedBudgetMutation):
            line.event_id = line.event_id


# ═══════════════════════════════════════════════════════════════════
# Collaborator State Guards
# ═══════════════════════════════════════════════════════════════════


class TestCollaboratorStateGuards:
    def _collab(self, active=True):
        return Collaborator(
            id=_uid(), event_id=_uid(), user_id=_uid(),
            role=CollaboratorRole.CO_PLANNER, invited_by_id=_uid(),
            is_active=active,
        )

    def test_remove_active_succeeds(self):
        c = self._collab(True)
        c.remove()
        assert c.is_active is False
        assert c.removed_at is not None

    def test_remove_already_removed_raises(self):
        c = self._collab(False)
        with pytest.raises(CollaboratorAlreadyRemoved):
            c.remove()

    def test_reactivate_inactive_succeeds(self):
        c = self._collab(False)
        c.reactivate()
        assert c.is_active is True
        assert c.removed_at is None

    def test_reactivate_already_active_raises(self):
        c = self._collab(True)
        with pytest.raises(CollaboratorAlreadyActive):
            c.reactivate()

    def test_change_role_on_inactive_raises(self):
        c = self._collab(False)
        with pytest.raises(CannotModifyInactiveCollaborator):
            c.change_role(CollaboratorRole.VENDOR)

    def test_change_role_on_active_succeeds(self):
        c = self._collab(True)
        c.change_role(CollaboratorRole.VENDOR)
        assert c.role == CollaboratorRole.VENDOR

    def test_change_role_invalid_role_rejected(self):
        c = self._collab(True)
        with pytest.raises(Exception):
            c.change_role("fake_role")

    def test_remove_preserves_id(self):
        c = self._collab(True)
        orig_id = c.id
        c.remove()
        assert c.id == orig_id


# ═══════════════════════════════════════════════════════════════════
# Invitation State Machine
# ═══════════════════════════════════════════════════════════════════


class TestInvitationStateMachine:
    def _inv(self, status=InvitationStatus.NOT_SENT):
        return GuestInvitation(
            id=_uid(), guest_id=_uid(), event_id=_uid(),
            guest_email="test@example.com", guest_name="Test Guest",
            event_name="Test Event",
            event_date=datetime.now(UTC) + timedelta(days=30),
            event_venue="Test Venue", planner_name="Planner",
            status=status,
        )

    def test_mark_sent_from_not_sent(self):
        inv = self._inv(InvitationStatus.NOT_SENT)
        inv.mark_sent()
        assert inv.status == InvitationStatus.SENT
        assert inv.sent_at is not None

    def test_mark_sent_from_sent_raises(self):
        inv = self._inv(InvitationStatus.SENT)
        with pytest.raises(InvitationAlreadySent):
            inv.mark_sent()

    def test_mark_sent_from_reminder_raises(self):
        inv = self._inv(InvitationStatus.REMINDER_SENT)
        with pytest.raises(InvitationAlreadySent):
            inv.mark_sent()

    def test_mark_sent_from_bounced_raises(self):
        inv = self._inv(InvitationStatus.BOUNCED)
        with pytest.raises(InvitationAlreadySent):
            inv.mark_sent()

    def test_mark_bounced_from_sent(self):
        inv = self._inv(InvitationStatus.SENT)
        inv.mark_bounced()
        assert inv.status == InvitationStatus.BOUNCED

    def test_mark_bounced_from_not_sent_raises(self):
        inv = self._inv(InvitationStatus.NOT_SENT)
        with pytest.raises(InvitationNotSent):
            inv.mark_bounced()

    def test_mark_bounced_from_bounced_raises(self):
        inv = self._inv(InvitationStatus.BOUNCED)
        with pytest.raises(InvitationNotSent):
            inv.mark_bounced()

    def test_mark_opened_from_not_sent_silent(self):
        inv = self._inv(InvitationStatus.NOT_SENT)
        inv.mark_opened()
        assert inv.status == InvitationStatus.NOT_SENT

    def test_mark_opened_from_sent(self):
        inv = self._inv(InvitationStatus.SENT)
        inv.mark_opened()
        assert inv.status == InvitationStatus.OPENED
        assert inv.opened_at is not None


class TestInvitationTokenValidation:
    def _inv(self, status=InvitationStatus.NOT_SENT):
        return GuestInvitation(
            id=_uid(), guest_id=_uid(), event_id=_uid(),
            guest_email="test@example.com", guest_name="Test Guest",
            event_name="Test Event",
            event_date=datetime.now(UTC) + timedelta(days=30),
            event_venue="Test Venue", planner_name="Planner",
            status=status,
        )

    def test_empty_token_rejected(self):
        inv = self._inv()
        with pytest.raises(InvalidRsvpToken, match="required"):
            inv.validate_token("")

    def test_short_token_rejected(self):
        inv = self._inv()
        with pytest.raises(InvalidRsvpToken, match="too short"):
            inv.validate_token("short")

    def test_wrong_token_rejected(self):
        inv = self._inv()
        wrong = "x" * 48
        with pytest.raises(InvalidRsvpToken, match="does not match"):
            inv.validate_token(wrong)

    def test_correct_token_accepted(self):
        inv = self._inv()
        inv.validate_token(inv.rsvp_token)

    def test_record_rsvp_rejects_non_enum(self):
        inv = self._inv(InvitationStatus.SENT)
        with pytest.raises(InvalidRsvpToken, match="RsvpResponse"):
            inv.record_rsvp("accepted")


# ═══════════════════════════════════════════════════════════════════
# GuestEntry Table Assignment
# ═══════════════════════════════════════════════════════════════════


class TestGuestTableAssignment:
    def _guest(self, table="Table 1"):
        return GuestEntry(
            id=_uid(), event_id=_uid(), full_name="Guest",
            table_assignment=table,
        )

    def test_blank_table_rejected(self):
        g = self._guest()
        with pytest.raises(InvalidGuestEntry, match="must not be blank"):
            g.assign_table("")
        assert g.table_assignment == "Table 1"

    def test_whitespace_table_rejected(self):
        g = self._guest()
        with pytest.raises(InvalidGuestEntry, match="must not be blank"):
            g.assign_table("   ")
        assert g.table_assignment == "Table 1"

    def test_valid_table_accepted(self):
        g = self._guest()
        g.assign_table("Table 5")
        assert g.table_assignment == "Table 5"


# ═══════════════════════════════════════════════════════════════════
# Money Precision
# ═══════════════════════════════════════════════════════════════════


class TestMoneyPrecision:
    def test_normal_precision(self):
        m = Money("1234.56")
        assert m.amount == Decimal("1234.56")

    def test_zero_decimal(self):
        m = Money("100")
        assert m.amount == Decimal("100")

    def test_too_many_decimals_rejected(self):
        with pytest.raises(ValueError, match="too many decimal places"):
            Money("1.12345")

    def test_negative_zero_normalized(self):
        m = Money(Decimal("-0"))
        assert m.amount == Decimal("0")
        assert m.amount.as_tuple().sign == 0

    def test_invalid_string_rejected(self):
        with pytest.raises(TypeError, match="not a valid decimal"):
            Money("abc")

    def test_negative_money_allowed(self):
        m = Money("-50")
        assert m.amount == Decimal("-50")

    def test_overflow_rejected(self):
        with pytest.raises(ValueError):
            Money("999999999999999.99")

    def test_max_amount_accepted(self):
        m = Money("99999999999999.9999")
        assert m.amount == Decimal("99999999999999.9999")

    def test_negative_max_accepted(self):
        m = Money("-99999999999999.9999")
        assert m.amount == Decimal("-99999999999999.9999")

    def test_exact_4_decimals(self):
        m = Money("1.1234")
        assert m.amount == Decimal("1.1234")

    def test_5_decimals_rejected(self):
        with pytest.raises(ValueError, match="too many decimal places"):
            Money("1.12345")


# ═══════════════════════════════════════════════════════════════════
# Workspace Entity Validation
# ═══════════════════════════════════════════════════════════════════


class TestWorkspaceEntityValidation:
    def test_stage_blank_name(self):
        with pytest.raises(WorkspaceError, match="name must not be blank"):
            EventStage(id=_uid(), event_id=_uid(), name="", slug="s")

    def test_stage_blank_slug(self):
        with pytest.raises(WorkspaceError, match="slug must not be blank"):
            EventStage(id=_uid(), event_id=_uid(), name="Stage", slug="")

    def test_stage_invalid_slug(self):
        with pytest.raises(WorkspaceError, match="slug"):
            EventStage(id=_uid(), event_id=_uid(), name="Stage", slug="Invalid!")

    def test_stage_valid_slug(self):
        s = EventStage(id=_uid(), event_id=_uid(), name="Stage", slug="stage-1")
        assert s.slug == "stage-1"

    def test_task_blank_title(self):
        with pytest.raises(WorkspaceError, match="title must not be blank"):
            EventTask(id=_uid(), event_id=_uid(), stage_id=_uid(), title="")

    def test_task_valid_title(self):
        t = EventTask(id=_uid(), event_id=_uid(), stage_id=_uid(), title="Book venue")
        assert t.title == "Book venue"

    def test_budget_item_blank_name(self):
        with pytest.raises(WorkspaceError, match="must not be blank"):
            EventBudgetItem(
                id=_uid(), event_id=_uid(), stage_id=_uid(),
                category="catering", item="",
            )

    def test_vendor_req_blank_title(self):
        with pytest.raises(WorkspaceError, match="must not be blank"):
            EventVendorRequirement(
                id=_uid(), event_id=_uid(), stage_id=_uid(),
                category="photography", title="",
            )

    def test_timeline_item_blank_title(self):
        with pytest.raises(WorkspaceError, match="title must not be blank"):
            EventTimelineItem(id=_uid(), event_id=_uid(), title="")


class TestWorkspaceDocumentURL:
    def _doc(self, url="https://storage.example.com/file.pdf"):
        return EventDocument(id=_uid(), event_id=_uid(), title="Contract", file_url=url)

    def test_http_rejected(self):
        with pytest.raises(Exception):
            self._doc(url="http://storage.example.com/file.pdf")

    def test_ftp_rejected(self):
        with pytest.raises(Exception):
            self._doc(url="ftp://storage.example.com/file.pdf")

    def test_javascript_rejected(self):
        with pytest.raises(Exception):
            self._doc(url="javascript:alert(1)")

    def test_empty_url_accepted(self):
        doc = self._doc(url="")
        assert doc.file_url == ""

    def test_https_accepted(self):
        doc = self._doc(url="https://storage.example.com/file.pdf")
        assert doc.file_url == "https://storage.example.com/file.pdf"


# ═══════════════════════════════════════════════════════════════════
# AggregateRoot Event Queue
# ═══════════════════════════════════════════════════════════════════


class TestAggregateRootEventQueue:
    def test_pull_returns_copy(self):
        e = Event.create(
            id=_uid(), planner_id=_uid(), name="T",
            event_type=EventType.WEDDING, event_date=date(2030, 12, 1),
        )
        events1 = e.pull_events()
        events2 = e.pull_events()
        assert len(events1) == 1  # EventCreated from factory
        assert events2 == []  # already cleared

    def test_pulled_list_independence(self):
        e = Event.create(
            id=_uid(), planner_id=_uid(), name="T",
            event_type=EventType.WEDDING, event_date=date(2030, 12, 1),
        )
        events = e.pull_events()
        events.clear()
        assert e._pending_event_count() == 0


# ═══════════════════════════════════════════════════════════════════
# Cross-Aggregate Mutation Prevention
# ═══════════════════════════════════════════════════════════════════


class TestCrossAggregateMutationPrevention:
    def test_budget_line_event_id_immutable(self):
        line = BudgetLine(
            id=_uid(), event_id=_uid(), category=BudgetCategory.VENUE,
            description="Venue", estimated_cost=1000.0,
        )
        with pytest.raises(UnauthorizedBudgetMutation):
            line.event_id = _uid()

    def test_budget_line_id_immutable(self):
        line = BudgetLine(
            id=_uid(), event_id=_uid(), category=BudgetCategory.VENUE,
            description="Venue", estimated_cost=1000.0,
        )
        with pytest.raises(UnauthorizedBudgetMutation):
            line.id = _uid()

    def test_collaborator_role_change_preserves_event_id(self):
        c = Collaborator(
            id=_uid(), event_id=_uid(), user_id=_uid(),
            role=CollaboratorRole.CO_PLANNER, invited_by_id=_uid(),
        )
        orig = c.event_id
        c.change_role(CollaboratorRole.VENDOR)
        assert c.event_id == orig
