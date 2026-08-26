import inspect
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import get_type_hints
from unittest.mock import call, create_autospec

import pytest

from domain.events.budget.entity import BudgetLine
from domain.events.budget.interfaces import IBudgetLineRepository
from domain.events.budget.value_objects import BudgetCategory
from domain.events.checklists.entity import Checklist
from domain.events.checklists.interfaces import (
    IChecklistItemRepository,
    IChecklistRepository,
)
from domain.events.checklists.item import ChecklistItem
from domain.events.event.entity import Event
from domain.events.event.interfaces import IEventRepository
from domain.events.event.value_objects import EventType
from domain.events.guests.entity import GuestEntry
from domain.events.guests.interfaces import IGuestEntryRepository
from domain.events.timeline.entity import TimelineBlock
from domain.events.timeline.interfaces import ITimelineBlockRepository


@dataclass(frozen=True)
class RepositoryContract:
    repository: type
    methods: dict[str, tuple[list[tuple[str, object]], object]]
    calls: list[tuple[str, tuple[object, ...]]]


def _event() -> Event:
    return Event(
        id=uuid.uuid4(),
        planner_id=uuid.uuid4(),
        name="Wedding",
        event_type=EventType.WEDDING,
        event_date=date(2030, 5, 1),
    )


def _checklist() -> Checklist:
    return Checklist(id=uuid.uuid4(), event_id=uuid.uuid4(), name="Planning", due_date=date(2030, 6, 1))


def _checklist_item() -> ChecklistItem:
    return ChecklistItem(
        id=uuid.uuid4(), checklist_id=uuid.uuid4(), description="Book venue"
    )


def _budget_line() -> BudgetLine:
    return BudgetLine(
        id=uuid.uuid4(),
        event_id=uuid.uuid4(),
        category=BudgetCategory.VENUE,
        description="Venue",
        estimated_cost=1000.0,
    )


def _guest() -> GuestEntry:
    return GuestEntry(id=uuid.uuid4(), event_id=uuid.uuid4(), full_name="Guest One")


def _timeline_block() -> TimelineBlock:
    start = datetime(2026, 5, 1, 10, 0, tzinfo=UTC)
    return TimelineBlock(
        id=uuid.uuid4(),
        event_id=uuid.uuid4(),
        title="Ceremony",
        start_time=start,
        end_time=start + timedelta(hours=1),
    )


EVENT_ID = uuid.uuid4()
PLANNER_ID = uuid.uuid4()
CHECKLIST_ID = uuid.uuid4()
ITEM_ID = uuid.uuid4()
BUDGET_LINE_ID = uuid.uuid4()
GUEST_ID = uuid.uuid4()
TIMELINE_BLOCK_ID = uuid.uuid4()

CONTRACTS = [
    RepositoryContract(
        repository=IEventRepository,
        methods={
            "get_by_id": ([("event_id", uuid.UUID)], Event | None),
            "list_by_planner": ([("planner_id", uuid.UUID)], list[Event]),
            "list_active_due_events": ([("due_date", date)], list[Event]),
            "save": ([("event", Event)], Event),
        },
        calls=[
            ("get_by_id", (EVENT_ID,)),
            ("list_by_planner", (PLANNER_ID,)),
            ("save", (_event(),)),
        ],
    ),
    RepositoryContract(
        repository=IChecklistRepository,
        methods={
            "get_by_id": ([("checklist_id", uuid.UUID)], Checklist | None),
            "get_by_id_include_deleted": ([("checklist_id", uuid.UUID)], Checklist | None),
            "list_by_event": ([("event_id", uuid.UUID)], list[Checklist]),
            "list_pending_overdue": ([("as_of_date", date)], list[Checklist]),
            "save": ([("checklist", Checklist)], Checklist),
            "delete": ([("checklist_id", uuid.UUID)], type(None)),
        },
        calls=[
            ("get_by_id", (CHECKLIST_ID,)),
            ("list_by_event", (EVENT_ID,)),
            ("save", (_checklist(),)),
            ("delete", (CHECKLIST_ID,)),
        ],
    ),
    RepositoryContract(
        repository=IChecklistItemRepository,
        methods={
            "get_by_id": ([("item_id", uuid.UUID)], ChecklistItem | None),
            "list_by_checklist": ([("checklist_id", uuid.UUID)], list[ChecklistItem]),
            "save": ([("item", ChecklistItem)], ChecklistItem),
            "delete": ([("item_id", uuid.UUID)], type(None)),
            "count_by_event": (
                [("event_id", uuid.UUID)],
                tuple[int, int],
            ),
        },
        calls=[
            ("get_by_id", (ITEM_ID,)),
            ("list_by_checklist", (CHECKLIST_ID,)),
            ("save", (_checklist_item(),)),
            ("delete", (ITEM_ID,)),
        ],
    ),
    RepositoryContract(
        repository=IBudgetLineRepository,
        methods={
            "get_by_id": ([("line_id", uuid.UUID)], BudgetLine | None),
            "list_by_event": ([("event_id", uuid.UUID)], list[BudgetLine]),
            "save": ([("line", BudgetLine)], BudgetLine),
            "delete": ([("line_id", uuid.UUID)], type(None)),
            "sum_costs_by_event": (
                [("event_id", uuid.UUID)],
                tuple[float, float],
            ),
        },
        calls=[
            ("get_by_id", (BUDGET_LINE_ID,)),
            ("list_by_event", (EVENT_ID,)),
            ("save", (_budget_line(),)),
            ("delete", (BUDGET_LINE_ID,)),
        ],
    ),
    RepositoryContract(
        repository=IGuestEntryRepository,
        methods={
            "get_by_id": ([("guest_id", uuid.UUID)], GuestEntry | None),
            "list_by_event": ([("event_id", uuid.UUID)], list[GuestEntry]),
            "save": ([("guest", GuestEntry)], GuestEntry),
            "delete": ([("guest_id", uuid.UUID)], type(None)),
        },
        calls=[
            ("get_by_id", (GUEST_ID,)),
            ("list_by_event", (EVENT_ID,)),
            ("save", (_guest(),)),
            ("delete", (GUEST_ID,)),
        ],
    ),
    RepositoryContract(
        repository=ITimelineBlockRepository,
        methods={
            "get_by_id": ([("block_id", uuid.UUID)], TimelineBlock | None),
            "list_by_event": ([("event_id", uuid.UUID)], list[TimelineBlock]),
            "save": ([("block", TimelineBlock)], TimelineBlock),
            "delete": ([("block_id", uuid.UUID)], type(None)),
        },
        calls=[
            ("get_by_id", (TIMELINE_BLOCK_ID,)),
            ("list_by_event", (EVENT_ID,)),
            ("save", (_timeline_block(),)),
            ("delete", (TIMELINE_BLOCK_ID,)),
        ],
    ),
]


@pytest.mark.parametrize(
    "contract", CONTRACTS, ids=lambda contract: contract.repository.__name__
)
def test_event_repository_interface_method_signatures_are_current_contract(contract):
    assert contract.repository.__abstractmethods__ == frozenset(contract.methods)

    for method_name, (expected_params, expected_return) in contract.methods.items():
        method = getattr(contract.repository, method_name)
        signature = inspect.signature(method)
        hints = get_type_hints(method)

        assert tuple(signature.parameters) == (
            "self",
            *(name for name, _ in expected_params),
        )
        for name, expected_type in expected_params:
            assert hints[name] is expected_type
        assert hints["return"] == expected_return


@pytest.mark.parametrize(
    "contract", CONTRACTS, ids=lambda contract: contract.repository.__name__
)
def test_event_repository_autospec_mocks_accept_current_call_shapes(contract):
    repo = create_autospec(contract.repository, instance=True, spec_set=True)

    for method_name, args in contract.calls:
        getattr(repo, method_name)(*args)

    assert repo.method_calls == [
        call.__getattr__(method_name)(*args) for method_name, args in contract.calls
    ]


@pytest.mark.parametrize(
    "contract", CONTRACTS, ids=lambda contract: contract.repository.__name__
)
def test_event_repository_autospec_mocks_reject_unknown_methods_and_missing_required_args(
    contract,
):
    repo = create_autospec(contract.repository, instance=True, spec_set=True)
    first_method = next(iter(contract.methods))

    with pytest.raises(AttributeError):
        repo.not_a_repository_method  # noqa: B018 - attribute access must raise for unknown methods

    with pytest.raises(TypeError):
        getattr(repo, first_method)()
