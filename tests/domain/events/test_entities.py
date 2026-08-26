import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from freezegun import freeze_time

from domain.events.budget.entity import BudgetLine, UnauthorizedBudgetMutation
from domain.events.budget.errors import NegativeBudgetAmount
from domain.events.budget.value_objects import BudgetCategory
from domain.events.checklists.entity import Checklist
from domain.events.checklists.errors import InvalidChecklistItem
from domain.events.checklists.item import ChecklistItem
from domain.events.checklists.value_objects import (
    ChecklistItemStatus,
    InvalidChecklistStatusTransition,
)
from domain.events.event.entity import Event, EventCreated
from domain.events.event.errors import InvalidEventDetails
from domain.events.event.status import EventStatus
from domain.events.event.value_objects import EventType
from domain.events.guests.entity import GuestEntry
from domain.events.guests.errors import InvalidGuestEntry
from domain.events.guests.value_objects import RSVPStatus
from domain.events.shared.money import Money
from domain.events.timeline.entity import TimelineBlock
from domain.events.timeline.errors import InvalidTimelineRange


class TestEvent:
    def test_constructor_records_no_events_for_hydration(self):
        event = Event(
            id=uuid.uuid4(),
            planner_id=uuid.uuid4(),
            name="Wedding",
            event_type=EventType.WEDDING,
            event_date=date(2030, 6, 15),
        )

        assert event.pull_events() == []

    def test_create_records_event_created(self):
        event_id = uuid.uuid4()
        planner_id = uuid.uuid4()

        event = Event.create(
            id=event_id,
            planner_id=planner_id,
            name="Wedding",
            event_type=EventType.WEDDING,
            event_date=date(2030, 6, 15),
        )

        events = event.pull_events()
        assert len(events) == 1
        assert isinstance(events[0], EventCreated)
        assert events[0].event_id == event_id
        assert events[0].planner_id == planner_id
        assert event.pull_events() == []

    def test_create_event(self):
        event = Event(
            id=uuid.uuid4(),
            planner_id=uuid.uuid4(),
            name="Wedding",
            event_type=EventType.WEDDING,
            event_date=date(2030, 6, 15),
        )
        assert event.expected_guests == 0

    def test_update_details(self):
        event = Event(
            id=uuid.uuid4(),
            planner_id=uuid.uuid4(),
            name="Old",
            event_type=EventType.CORPORATE,
            event_date=date(2030, 1, 1),
        )
        frozen_time = datetime(2025, 1, 1, 12, 0, 0, tzinfo=UTC)
        with freeze_time(frozen_time):
            event.update_details(name="New Name", expected_guests=100)
        assert event.name == "New Name"
        assert event.expected_guests == 100
        assert event.updated_at == frozen_time

    def test_update_details_rejects_terminal_status(self):
        """Archived/cancelled events cannot be mutated (§2 — terminal status guard)."""
        event = Event(
            id=uuid.uuid4(),
            planner_id=uuid.uuid4(),
            name="Old",
            event_type=EventType.CORPORATE,
            event_date=date(2030, 1, 1),
            status=EventStatus.ARCHIVED,
        )

        with pytest.raises(InvalidEventDetails, match="archived event"):
            event.update_details(name="New")

        assert event.name == "Old"

    def test_soft_delete_and_restore(self):
        """Soft-delete flag is toggleable (§2 — is_deleted)."""
        event = Event(
            id=uuid.uuid4(),
            planner_id=uuid.uuid4(),
            name="Wedding",
            event_type=EventType.WEDDING,
            event_date=date(2030, 6, 15),
        )
        assert event.is_deleted is False
        event.soft_delete()
        assert event.is_deleted is True
        event.restore()
        assert event.is_deleted is False

    def test_rejects_expected_guests_over_ceiling(self):
        """Absurd guest counts are rejected (§2 — expected_guests cap)."""
        with pytest.raises(InvalidEventDetails, match="must not exceed"):
            Event(
                id=uuid.uuid4(),
                planner_id=uuid.uuid4(),
                name="Mega Event",
                event_type=EventType.CORPORATE,
                event_date=date(2030, 1, 1),
                expected_guests=200_000,
            )

    def test_rejects_negative_total_budget(self):
        """Negative total budget is rejected (§2 — budget sign check)."""
        with pytest.raises(InvalidEventDetails, match="must not be negative"):
            Event(
                id=uuid.uuid4(),
                planner_id=uuid.uuid4(),
                name="Wedding",
                event_type=EventType.WEDDING,
                event_date=date(2030, 1, 1),
                total_budget=Money(-500),
            )

    def test_update_details_updates_all_non_none_fields_and_preserves_omitted_fields(
        self,
    ):
        original_date = date(2030, 1, 1)
        event = Event(
            id=uuid.uuid4(),
            planner_id=uuid.uuid4(),
            name="Old",
            event_type=EventType.CORPORATE,
            event_date=original_date,
            venue="Old Venue",
            expected_guests=20,
            total_budget=1000.0,
        )
        frozen_time = datetime(2025, 2, 1, 12, 0, 0, tzinfo=UTC)

        with freeze_time(frozen_time):
            event.update_details(
                name="New",
                event_type=EventType.WEDDING,
                venue="New Venue",
                expected_guests=75,
            )

        assert event.name == "New"
        assert event.event_type == EventType.WEDDING
        assert event.event_date == original_date
        assert event.venue == "New Venue"
        assert event.expected_guests == 75
        assert event.total_budget == Money("1000.0")
        assert event.updated_at == frozen_time

    def test_constructor_rejects_blank_name(self):
        with pytest.raises(InvalidEventDetails, match="Event name must not be blank"):
            Event(
                id=uuid.uuid4(),
                planner_id=uuid.uuid4(),
                name=" ",
                event_type=EventType.CORPORATE,
                event_date=date(2030, 3, 1),
            )

    def test_constructor_rejects_negative_expected_guests(self):
        with pytest.raises(
            InvalidEventDetails,
            match="Expected guests must be greater than or equal to 0",
        ):
            Event(
                id=uuid.uuid4(),
                planner_id=uuid.uuid4(),
                name="Original",
                event_type=EventType.CORPORATE,
                event_date=date(2030, 3, 1),
                expected_guests=-1,
            )

    def test_update_details_rejects_blank_name_without_changing_event(self):
        event = Event(
            id=uuid.uuid4(),
            planner_id=uuid.uuid4(),
            name="Original",
            event_type=EventType.CORPORATE,
            event_date=date(2030, 3, 1),
            expected_guests=10,
            total_budget=500.0,
        )

        with pytest.raises(InvalidEventDetails, match="Event name must not be blank"):
            event.update_details(name="")

        assert event.name == "Original"
        assert event.expected_guests == 10

    def test_update_details_rejects_negative_expected_guests_without_changing_event(
        self,
    ):
        event = Event(
            id=uuid.uuid4(),
            planner_id=uuid.uuid4(),
            name="Original",
            event_type=EventType.CORPORATE,
            event_date=date(2030, 3, 1),
            expected_guests=10,
            total_budget=500.0,
        )

        with pytest.raises(
            InvalidEventDetails,
            match="Expected guests must be greater than or equal to 0",
        ):
            event.update_details(expected_guests=-5)

        assert event.name == "Original"
        assert event.expected_guests == 10


class TestChecklist:
    def test_rename_sets_name_and_updated_at(self):
        checklist = Checklist(
            id=uuid.uuid4(),
            event_id=uuid.uuid4(),
            name="Before",
            due_date=date(2030, 4, 1),
        )
        frozen_time = datetime(2025, 4, 1, 10, 0, 0, tzinfo=UTC)

        with freeze_time(frozen_time):
            checklist.rename("After")

        assert checklist.name == "After"
        assert checklist.updated_at == frozen_time

    def test_rename_rejects_blank_name(self):
        """Business rule: checklist names must not be blank."""
        checklist = Checklist(
            id=uuid.uuid4(),
            event_id=uuid.uuid4(),
            name="Before",
            due_date=date(2030, 4, 1),
        )

        with pytest.raises(InvalidChecklistItem, match="must not be blank"):
            checklist.rename("")

        assert checklist.name == "Before"

    def test_constructor_rejects_blank_name(self):
        """Business rule: checklist names must not be blank at construction."""
        with pytest.raises(InvalidChecklistItem, match="must not be blank"):
            Checklist(
                id=uuid.uuid4(),
                event_id=uuid.uuid4(),
                name="",
                due_date=date(2030, 4, 1),
            )

    def test_constructor_rejects_whitespace_only_name(self):
        with pytest.raises(InvalidChecklistItem, match="must not be blank"):
            Checklist(
                id=uuid.uuid4(),
                event_id=uuid.uuid4(),
                name="   ",
                due_date=date(2030, 4, 1),
            )


class TestChecklistItem:
    def test_mark_completed(self):
        """PENDING → IN_PROGRESS → COMPLETED is the valid path.

        Direct PENDING → COMPLETED is not in the state machine.
        """
        item = ChecklistItem(
            id=uuid.uuid4(),
            checklist_id=uuid.uuid4(),
            description="Do something",
            status=ChecklistItemStatus.PENDING,
        )
        frozen_time = datetime(2025, 1, 1, 0, 0, 0, tzinfo=UTC)
        with freeze_time(frozen_time):
            item.mark_in_progress()
            item.mark_completed()
        assert item.status == ChecklistItemStatus.COMPLETED
        assert item.updated_at == frozen_time

    def test_mark_completed_rejects_pending_directly(self):
        """PENDING → COMPLETED is not a valid transition."""
        item = ChecklistItem(
            id=uuid.uuid4(),
            checklist_id=uuid.uuid4(),
            description="Do something",
            status=ChecklistItemStatus.PENDING,
        )
        with pytest.raises(InvalidChecklistStatusTransition):
            item.mark_completed()
        assert item.status == ChecklistItemStatus.PENDING

    def test_mark_in_progress_sets_status_and_updated_at(self):
        item = ChecklistItem(
            id=uuid.uuid4(),
            checklist_id=uuid.uuid4(),
            description="Do something",
            status=ChecklistItemStatus.PENDING,
        )
        frozen_time = datetime(2025, 5, 1, 0, 0, 0, tzinfo=UTC)

        with freeze_time(frozen_time):
            item.mark_in_progress()

        assert item.status == ChecklistItemStatus.IN_PROGRESS
        assert item.updated_at == frozen_time

    def test_mark_in_progress_rejects_completed_item(self):
        """Completed items cannot move backwards (§4 — state machine fix)."""
        item = ChecklistItem(
            id=uuid.uuid4(),
            checklist_id=uuid.uuid4(),
            description="Do something",
            status=ChecklistItemStatus.COMPLETED,
        )

        with pytest.raises(InvalidChecklistStatusTransition):
            item.mark_in_progress()

        assert item.status == ChecklistItemStatus.COMPLETED

    def test_constructor_rejects_blank_description(self):
        with pytest.raises(
            InvalidChecklistItem, match="Checklist item description must not be blank"
        ):
            ChecklistItem(
                id=uuid.uuid4(),
                checklist_id=uuid.uuid4(),
                description=" ",
            )

    def test_update_sets_provided_fields_and_updated_at(self):
        item = ChecklistItem(
            id=uuid.uuid4(),
            checklist_id=uuid.uuid4(),
            description="Before",
            due_date=date(2025, 5, 1),
        )
        frozen_time = datetime(2025, 5, 2, 9, 0, 0, tzinfo=UTC)

        with freeze_time(frozen_time):
            item.update(description="After", due_date=date(2025, 5, 10))

        assert item.description == "After"
        assert item.due_date == date(2025, 5, 10)
        assert item.updated_at == frozen_time

    def test_update_preserves_omitted_fields(self):
        original_due_date = date(2025, 5, 1)
        item = ChecklistItem(
            id=uuid.uuid4(),
            checklist_id=uuid.uuid4(),
            description="Before",
            due_date=original_due_date,
        )

        item.update(description="After")

        assert item.description == "After"
        assert item.due_date == original_due_date

    def test_update_rejects_invalid_description_without_changing_item(self):
        item = ChecklistItem(
            id=uuid.uuid4(),
            checklist_id=uuid.uuid4(),
            description="Before",
        )

        with pytest.raises(
            InvalidChecklistItem, match="Checklist item description must not be blank"
        ):
            item.update(description="")

        assert item.description == "Before"

    def test_update_rejects_datetime_due_date(self):
        item = ChecklistItem(
            id=uuid.uuid4(),
            checklist_id=uuid.uuid4(),
            description="Before",
        )

        with pytest.raises(ValueError, match="Due date must be a date"):
            item.update(due_date=datetime(2025, 5, 1, tzinfo=UTC))


class TestBudgetLine:
    def test_update_estimate_sets_amount_and_updated_at(self):
        line = BudgetLine(
            id=uuid.uuid4(),
            event_id=uuid.uuid4(),
            category=BudgetCategory.VENUE,
            description="Venue",
            estimated_cost=1000.0,
        )
        frozen_time = datetime(2025, 6, 1, 8, 0, 0, tzinfo=UTC)

        with freeze_time(frozen_time):
            line.update_estimate(1250.5)

        assert line.estimated_cost == Money("1250.5")
        assert line.updated_at == frozen_time

    def test_constructor_rejects_negative_estimated_cost(self):
        with pytest.raises(
            NegativeBudgetAmount,
            match="Estimated cost must be greater than or equal to 0",
        ):
            BudgetLine(
                id=uuid.uuid4(),
                event_id=uuid.uuid4(),
                category=BudgetCategory.OTHER,
                description="Adjustment",
                estimated_cost=-1.0,
            )

    def test_constructor_rejects_negative_actual_cost(self):
        with pytest.raises(
            NegativeBudgetAmount, match="Actual cost must be greater than or equal to 0"
        ):
            BudgetLine(
                id=uuid.uuid4(),
                event_id=uuid.uuid4(),
                category=BudgetCategory.OTHER,
                description="Adjustment",
                estimated_cost=100.0,
                actual_cost=-1.0,
            )

    def test_update_estimate_rejects_negative_amount_without_changing_line(self):
        line = BudgetLine(
            id=uuid.uuid4(),
            event_id=uuid.uuid4(),
            category=BudgetCategory.OTHER,
            description="Adjustment",
            estimated_cost=100.0,
        )

        with pytest.raises(
            NegativeBudgetAmount,
            match="Estimated cost must be greater than or equal to 0",
        ):
            line.update_estimate(-10.0)

        assert line.estimated_cost == Money("100.0")

    def test_set_actual_cost_sets_amount_and_updated_at(self):
        line = BudgetLine(
            id=uuid.uuid4(),
            event_id=uuid.uuid4(),
            category=BudgetCategory.VENUE,
            description="Venue",
            estimated_cost=1000.0,
        )
        frozen_time = datetime(2025, 6, 1, 9, 0, 0, tzinfo=UTC)

        with freeze_time(frozen_time):
            line.set_actual_cost(1200.5)

        assert line.actual_cost == Money("1200.5")
        assert line.updated_at == frozen_time

    def test_set_actual_cost_rejects_negative_amount_without_changing_line(self):
        line = BudgetLine(
            id=uuid.uuid4(),
            event_id=uuid.uuid4(),
            category=BudgetCategory.OTHER,
            description="Adjustment",
            estimated_cost=10.0,
            actual_cost=5.0,
        )

        with pytest.raises(
            NegativeBudgetAmount, match="Actual cost must be greater than or equal to 0"
        ):
            line.set_actual_cost(-25.75)

        assert line.estimated_cost == Money("10.0")
        assert line.actual_cost == Money("5.0")

    def test_constructor_rejects_blank_description(self):
        with pytest.raises(NegativeBudgetAmount, match="must not be blank"):
            BudgetLine(
                id=uuid.uuid4(),
                event_id=uuid.uuid4(),
                category=BudgetCategory.OTHER,
                description="",
                estimated_cost=100.0,
            )

    def test_id_immutable_after_construction(self):
        line = BudgetLine(
            id=uuid.uuid4(),
            event_id=uuid.uuid4(),
            category=BudgetCategory.VENUE,
            description="Venue",
            estimated_cost=1000.0,
        )
        original_id = line.id
        with pytest.raises(UnauthorizedBudgetMutation):
            line.id = uuid.uuid4()
        assert line.id == original_id

    def test_event_id_immutable_after_construction(self):
        line = BudgetLine(
            id=uuid.uuid4(),
            event_id=uuid.uuid4(),
            category=BudgetCategory.VENUE,
            description="Venue",
            estimated_cost=1000.0,
        )
        original_event_id = line.event_id
        with pytest.raises(UnauthorizedBudgetMutation):
            line.event_id = uuid.uuid4()
        assert line.event_id == original_event_id


class TestGuestEntry:
    def test_constructor_rejects_blank_full_name(self):
        with pytest.raises(
            InvalidGuestEntry, match="Guest full name must not be blank"
        ):
            GuestEntry(
                id=uuid.uuid4(),
                event_id=uuid.uuid4(),
                full_name=" ",
            )

    def test_update_rsvp_sets_status_and_updated_at(self):
        guest = GuestEntry(
            id=uuid.uuid4(),
            event_id=uuid.uuid4(),
            full_name="Guest One",
        )
        frozen_time = datetime(2025, 7, 1, 11, 0, 0, tzinfo=UTC)

        with freeze_time(frozen_time):
            guest.update_rsvp(RSVPStatus.ACCEPTED)

        assert guest.rsvp_status == RSVPStatus.ACCEPTED
        assert guest.updated_at == frozen_time

    def test_update_rsvp_rejects_raw_string_values(self):
        """Business rule: only RSVPStatus enum values are accepted."""
        guest = GuestEntry(
            id=uuid.uuid4(),
            event_id=uuid.uuid4(),
            full_name="Guest One",
        )

        with pytest.raises(InvalidGuestEntry, match="RSVPStatus"):
            guest.update_rsvp("unknown")  # type: ignore[arg-type]

        # Must not change state
        assert guest.rsvp_status == RSVPStatus.PENDING

    def test_update_rsvp_rejects_integer(self):
        guest = GuestEntry(
            id=uuid.uuid4(),
            event_id=uuid.uuid4(),
            full_name="Guest One",
        )
        with pytest.raises(InvalidGuestEntry, match="RSVPStatus"):
            guest.update_rsvp(1)  # type: ignore[arg-type]
        assert guest.rsvp_status == RSVPStatus.PENDING

    def test_assign_table_sets_table_and_updated_at(self):
        guest = GuestEntry(
            id=uuid.uuid4(),
            event_id=uuid.uuid4(),
            full_name="Guest One",
        )
        frozen_time = datetime(2025, 7, 1, 12, 0, 0, tzinfo=UTC)

        with freeze_time(frozen_time):
            guest.assign_table("Table 4")

        assert guest.table_assignment == "Table 4"
        assert guest.updated_at == frozen_time

    def test_assign_table_rejects_blank_table_name(self):
        """Business rule: table assignment must not be blank."""
        guest = GuestEntry(
            id=uuid.uuid4(),
            event_id=uuid.uuid4(),
            full_name="Guest One",
            table_assignment="Table 1",
        )

        with pytest.raises(InvalidGuestEntry, match="must not be blank"):
            guest.assign_table("")

        assert guest.table_assignment == "Table 1"

    def test_assign_table_rejects_whitespace_only(self):
        guest = GuestEntry(
            id=uuid.uuid4(),
            event_id=uuid.uuid4(),
            full_name="Guest One",
        )
        with pytest.raises(InvalidGuestEntry, match="must not be blank"):
            guest.assign_table("   ")
        assert guest.table_assignment is None

    def test_update_contact_sets_provided_fields_and_updated_at(self):
        guest = GuestEntry(
            id=uuid.uuid4(),
            event_id=uuid.uuid4(),
            full_name="Guest One",
            email="old@example.com",
            phone="+250788000000",
        )
        frozen_time = datetime(2025, 7, 2, 9, 0, 0, tzinfo=UTC)

        with freeze_time(frozen_time):
            guest.update_contact(
                full_name="Guest Two",
                email="new@example.com",
                phone="+250788111222",
            )

        assert guest.full_name == "Guest Two"
        assert guest.email == "new@example.com"
        assert guest.phone == "+250788111222"
        assert guest.updated_at == frozen_time

    def test_update_contact_preserves_omitted_fields(self):
        guest = GuestEntry(
            id=uuid.uuid4(),
            event_id=uuid.uuid4(),
            full_name="Guest One",
            email="old@example.com",
            phone="+250788000000",
        )

        guest.update_contact(email="new@example.com")

        assert guest.full_name == "Guest One"
        assert guest.email == "new@example.com"
        assert guest.phone == "+250788000000"

    def test_update_contact_rejects_blank_full_name_without_changing_guest(self):
        guest = GuestEntry(
            id=uuid.uuid4(),
            event_id=uuid.uuid4(),
            full_name="Guest One",
            email="old@example.com",
            phone="+250788000000",
        )

        with pytest.raises(
            InvalidGuestEntry, match="Guest full name must not be blank"
        ):
            guest.update_contact(full_name="", email="", phone="")

        assert guest.full_name == "Guest One"
        assert guest.email == "old@example.com"
        assert guest.phone == "+250788000000"

    def test_update_contact_rejects_invalid_email(self):
        """Invalid email format is rejected (§5 — CRLF/format validation)."""
        guest = GuestEntry(
            id=uuid.uuid4(),
            event_id=uuid.uuid4(),
            full_name="Guest One",
            email="old@example.com",
            phone="+250788000000",
        )

        with pytest.raises(InvalidGuestEntry):
            guest.update_contact(email="not-an-email")

        assert guest.email == "old@example.com"

    def test_update_contact_rejects_crlf_in_email(self):
        """CRLF injection in email is rejected (§5 — injection prevention)."""
        guest = GuestEntry(
            id=uuid.uuid4(),
            event_id=uuid.uuid4(),
            full_name="Guest One",
            email="old@example.com",
            phone="+250788000000",
        )

        with pytest.raises(InvalidGuestEntry, match="control characters"):
            guest.update_contact(email="evil@example.com\r\nBcc: hacker@evil.com")

        assert guest.email == "old@example.com"


class TestTimelineBlock:
    @pytest.mark.parametrize(
        ("start", "end"),
        [
            (
                datetime(2025, 8, 1, 10, 0, 0, tzinfo=UTC),
                datetime(2025, 8, 1, 10, 0, 0, tzinfo=UTC),
            ),
            (
                datetime(2025, 8, 1, 11, 0, 0, tzinfo=UTC),
                datetime(2025, 8, 1, 10, 0, 0, tzinfo=UTC),
            ),
        ],
    )
    def test_constructor_rejects_equal_or_reversed_times(self, start, end):
        with pytest.raises(
            InvalidTimelineRange, match="End time must be after start time"
        ):
            TimelineBlock(
                id=uuid.uuid4(),
                event_id=uuid.uuid4(),
                title="Ceremony",
                start_time=start,
                end_time=end,
            )

    def test_constructor_rejects_blank_title(self):
        """Business rule: timeline block title must not be blank."""
        start = datetime(2025, 8, 1, 10, 0, 0, tzinfo=UTC)
        with pytest.raises(InvalidTimelineRange, match="title must not be blank"):
            TimelineBlock(
                id=uuid.uuid4(),
                event_id=uuid.uuid4(),
                title="",
                start_time=start,
                end_time=start + timedelta(hours=1),
            )

    def test_constructor_rejects_whitespace_only_title(self):
        start = datetime(2025, 8, 1, 10, 0, 0, tzinfo=UTC)
        with pytest.raises(InvalidTimelineRange, match="title must not be blank"):
            TimelineBlock(
                id=uuid.uuid4(),
                event_id=uuid.uuid4(),
                title="   ",
                start_time=start,
                end_time=start + timedelta(hours=1),
            )

    def test_reschedule_sets_start_end_and_updated_at(self):
        start = datetime(2025, 8, 1, 10, 0, 0, tzinfo=UTC)
        end = start + timedelta(hours=1)
        block = TimelineBlock(
            id=uuid.uuid4(),
            event_id=uuid.uuid4(),
            title="Ceremony",
            start_time=start,
            end_time=end,
        )
        new_start = datetime(2025, 8, 1, 12, 0, 0, tzinfo=UTC)
        new_end = new_start + timedelta(minutes=45)
        frozen_time = datetime(2025, 8, 1, 9, 0, 0, tzinfo=UTC)

        with freeze_time(frozen_time):
            block.reschedule(new_start, new_end)

        assert block.start_time == new_start
        assert block.end_time == new_end
        assert block.updated_at == frozen_time

    @pytest.mark.parametrize(
        ("start", "end"),
        [
            (
                datetime(2025, 8, 1, 10, 0, 0, tzinfo=UTC),
                datetime(2025, 8, 1, 10, 0, 0, tzinfo=UTC),
            ),
            (
                datetime(2025, 8, 1, 11, 0, 0, tzinfo=UTC),
                datetime(2025, 8, 1, 10, 0, 0, tzinfo=UTC),
            ),
        ],
    )
    def test_reschedule_rejects_equal_or_reversed_times_without_changing_block(
        self, start, end
    ):
        original_start = datetime(2025, 8, 1, 8, 0, 0, tzinfo=UTC)
        original_end = datetime(2025, 8, 1, 9, 0, 0, tzinfo=UTC)
        original_updated_at = datetime(2025, 8, 1, 7, 30, 0, tzinfo=UTC)
        block = TimelineBlock(
            id=uuid.uuid4(),
            event_id=uuid.uuid4(),
            title="Ceremony",
            start_time=original_start,
            end_time=original_end,
            updated_at=original_updated_at,
        )

        with pytest.raises(
            InvalidTimelineRange, match="End time must be after start time"
        ):
            block.reschedule(start, end)

        assert block.start_time == original_start
        assert block.end_time == original_end
        assert block.updated_at == original_updated_at
