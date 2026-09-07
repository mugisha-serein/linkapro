"""Workspace domain entities — enforce business rules for workspace items.

These entities provide domain-level validation and status transition logic.
The interface layer persists them via Django ORM but should route mutations
through these entities to ensure invariants are enforced.
"""

import re
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime
from urllib.parse import urlparse

from domain.events.shared.money import Money
from domain.events.shared.utils import utc_now
from domain.events.workspace.errors import (
    ConcurrencyConflict,
    InvalidDocumentURL,
    WorkspaceError,
)
from domain.events.workspace.value_objects import (
    BudgetItemStatus,
    StageStatus,
    TaskStatus,
    TimelineItemStatus,
    VendorRequirementStatus,
    validate_status_transition,
)

# ── Constants ──────────────────────────────────────────────────────

MAX_NAME_LENGTH = 200
MAX_TITLE_LENGTH = 200
MAX_DESCRIPTION_LENGTH = 5000
MAX_NOTES_LENGTH = 5000
MAX_SLUG_LENGTH = 100
MAX_VERSION = 100_000

# Allowed URL schemes for document file_url (SSRF / XSS prevention).
_ALLOWED_URL_SCHEMES: frozenset[str] = frozenset({"https"})

# If documents are self-hosted, restrict to your own bucket / CDN domain.
# Set to None to allow any hostname (only use during development).
_ALLOWED_URL_HOSTS: frozenset[str] | None = (
    None  # e.g. frozenset({"storage.example.com"})
)


def _coerce_to_enum(enum_cls, value):
    """Coerce a string or enum value to the given enum class."""
    if isinstance(value, enum_cls):
        return value
    return enum_cls(value)


@dataclass
class EventStage:
    """A workflow stage within an event workspace."""

    id: uuid.UUID
    event_id: uuid.UUID
    name: str
    slug: str
    description: str = ""
    status: StageStatus = StageStatus.NOT_STARTED
    order: int = 0
    version: int = 1
    created_at: datetime = field(default_factory=utc_now)
    updated_at: datetime = field(default_factory=utc_now)

    def __post_init__(self) -> None:
        self.status = _coerce_to_enum(StageStatus, self.status)
        self._validate_name(self.name)
        self._validate_slug(self.slug)

    def transition_status(self, new_status: StageStatus) -> None:
        """Validate and apply a status transition."""
        new_status = _coerce_to_enum(StageStatus, new_status)
        validate_status_transition(StageStatus, self.status.value, new_status.value)
        self.status = new_status
        self.version += 1
        self.updated_at = utc_now()

    @staticmethod
    def _validate_name(name: str) -> None:
        if not isinstance(name, str) or not name.strip():
            raise WorkspaceError("Stage name must not be blank")
        if len(name) > MAX_NAME_LENGTH:
            raise WorkspaceError(
                f"Stage name must not exceed {MAX_NAME_LENGTH} characters"
            )

    @staticmethod
    def _validate_slug(slug: str) -> None:
        if not isinstance(slug, str) or not slug.strip():
            raise WorkspaceError("Stage slug must not be blank")
        if len(slug) > MAX_SLUG_LENGTH:
            raise WorkspaceError(
                f"Stage slug must not exceed {MAX_SLUG_LENGTH} characters"
            )
        # Only allow lowercase alphanumeric, hyphens, and underscores.
        if not re.match(r"^[a-z0-9][a-z0-9\-_]*$", slug):
            raise WorkspaceError(
                "Stage slug must contain only lowercase letters, numbers, "
                "hyphens, and underscores, and must start with a letter or number"
            )


@dataclass
class EventTask:
    """A task within a workspace stage."""

    id: uuid.UUID
    event_id: uuid.UUID
    stage_id: uuid.UUID
    title: str
    description: str = ""
    status: TaskStatus = TaskStatus.PENDING
    due_date: date | None = None
    assigned_to: uuid.UUID | None = None
    notes: str = ""
    order: int = 0
    version: int = 1
    created_at: datetime = field(default_factory=utc_now)
    updated_at: datetime = field(default_factory=utc_now)

    def __post_init__(self) -> None:
        self.status = _coerce_to_enum(TaskStatus, self.status)
        self._validate_title(self.title)

    def transition_status(self, new_status: TaskStatus) -> None:
        """Validate and apply a status transition."""
        new_status = _coerce_to_enum(TaskStatus, new_status)
        validate_status_transition(TaskStatus, self.status.value, new_status.value)
        self.status = new_status
        self.version += 1
        self.updated_at = utc_now()

    def assign(self, assignee: uuid.UUID | None) -> None:
        """Assign the task to a user (by collaborator user_id) or clear."""
        self.assigned_to = assignee
        self.version += 1
        self.updated_at = utc_now()

    def set_due_date(self, due: date | None) -> None:
        """Set or clear the due date."""
        self.due_date = due
        self.version += 1
        self.updated_at = utc_now()

    def update_metadata(self, data: dict) -> None:
        """Update safe metadata fields with validation.

        Only metadata fields that have no separate Domain method are
        updated here.  ``status``, ``due_date``, and ``assigned_to``
        must go through their dedicated Domain methods.
        """
        if "title" in data:
            self._validate_title(data["title"])
            self.title = data["title"]
        if "description" in data:
            self.description = data["description"]
        if "notes" in data:
            self.notes = data["notes"]
        if "order" in data:
            self.order = data["order"]
        self.version += 1
        self.updated_at = utc_now()

    @staticmethod
    def _validate_title(title: str) -> None:
        if not isinstance(title, str) or not title.strip():
            raise WorkspaceError("Task title must not be blank")
        if len(title) > MAX_TITLE_LENGTH:
            raise WorkspaceError(
                f"Task title must not exceed {MAX_TITLE_LENGTH} characters"
            )


@dataclass
class EventBudgetItem:
    """A budget line within a workspace stage."""

    id: uuid.UUID
    event_id: uuid.UUID
    stage_id: uuid.UUID
    category: str
    item: str
    estimated_cost: Money = field(default_factory=lambda: Money(0))
    actual_cost: Money | None = None
    status: BudgetItemStatus = BudgetItemStatus.PLANNED
    notes: str = ""
    order: int = 0
    version: int = 1
    created_at: datetime = field(default_factory=utc_now)
    updated_at: datetime = field(default_factory=utc_now)

    def __post_init__(self) -> None:
        self.status = _coerce_to_enum(BudgetItemStatus, self.status)
        self.estimated_cost = self._coerce_money(self.estimated_cost)
        if self.actual_cost is not None:
            self.actual_cost = self._coerce_money(self.actual_cost)
        self._validate_costs()
        self._validate_item(self.item)

    def transition_status(self, new_status: BudgetItemStatus) -> None:
        """Validate and apply a status transition."""
        new_status = _coerce_to_enum(BudgetItemStatus, new_status)
        validate_status_transition(
            BudgetItemStatus, self.status.value, new_status.value
        )
        self.status = new_status
        self.version += 1
        self.updated_at = utc_now()

    def record_actual_cost(self, cost: Money) -> None:
        """Record the actual cost (e.g. after payment)."""
        cost = self._coerce_money(cost)
        if cost < Money(0):
            raise WorkspaceError("Actual cost must not be negative")
        self.actual_cost = cost
        self.version += 1
        self.updated_at = utc_now()

    def update_metadata(self, data: dict) -> None:
        """Update safe metadata fields with validation.

        Only metadata fields that have no separate Domain method are
        updated here.  ``status`` and ``actual_cost`` must go through
        their dedicated Domain methods.
        """
        if "item" in data:
            self._validate_item(data["item"])
            self.item = data["item"]
        if "category" in data:
            self.category = data["category"]
        if "estimated_cost" in data:
            self.estimated_cost = self._coerce_money(data["estimated_cost"])
        if "notes" in data:
            self.notes = data["notes"]
        if "order" in data:
            self.order = data["order"]
        self._validate_costs()
        self.version += 1
        self.updated_at = utc_now()

    def _validate_costs(self) -> None:
        if self.estimated_cost < Money(0):
            raise WorkspaceError("Estimated cost must not be negative")
        if self.actual_cost is not None and self.actual_cost < Money(0):
            raise WorkspaceError("Actual cost must not be negative")

    @staticmethod
    def _coerce_money(amount) -> Money:
        if isinstance(amount, Money):
            return amount
        if isinstance(amount, float):
            return Money(str(amount))
        return Money(amount)

    @staticmethod
    def _validate_item(item: str) -> None:
        if not isinstance(item, str) or not item.strip():
            raise WorkspaceError("Budget item name must not be blank")
        if len(item) > MAX_TITLE_LENGTH:
            raise WorkspaceError(
                f"Budget item name must not exceed {MAX_TITLE_LENGTH} characters"
            )


@dataclass
class EventVendorRequirement:
    """A vendor requirement within a workspace stage."""

    id: uuid.UUID
    event_id: uuid.UUID
    stage_id: uuid.UUID
    category: str
    title: str
    description: str = ""
    minimum_budget: Money | None = None
    maximum_budget: Money | None = None
    status: VendorRequirementStatus = VendorRequirementStatus.OPEN
    notes: str = ""
    order: int = 0
    version: int = 1
    created_at: datetime = field(default_factory=utc_now)
    updated_at: datetime = field(default_factory=utc_now)

    def __post_init__(self) -> None:
        self.status = _coerce_to_enum(VendorRequirementStatus, self.status)
        if self.minimum_budget is not None:
            self.minimum_budget = self._coerce_money(self.minimum_budget)
        if self.maximum_budget is not None:
            self.maximum_budget = self._coerce_money(self.maximum_budget)
        self._validate_budget_range()
        self._validate_title(self.title)

    def transition_status(self, new_status: VendorRequirementStatus) -> None:
        """Validate and apply a status transition."""
        new_status = _coerce_to_enum(VendorRequirementStatus, new_status)
        validate_status_transition(
            VendorRequirementStatus, self.status.value, new_status.value
        )
        self.status = new_status
        self.version += 1
        self.updated_at = utc_now()

    def update_metadata(self, data: dict) -> None:
        """Update safe metadata fields with validation.

        Only metadata fields that have no separate Domain method are
        updated here.  ``status`` must go through the dedicated
        ``transition_status`` Domain method.
        """
        if "title" in data:
            self._validate_title(data["title"])
            self.title = data["title"]
        if "category" in data:
            self.category = data["category"]
        if "description" in data:
            self.description = data["description"]
        if "minimum_budget" in data:
            mb = data["minimum_budget"]
            self.minimum_budget = self._coerce_money(mb) if mb is not None else None
        if "maximum_budget" in data:
            mb = data["maximum_budget"]
            self.maximum_budget = self._coerce_money(mb) if mb is not None else None
        if "notes" in data:
            self.notes = data["notes"]
        if "order" in data:
            self.order = data["order"]
        self._validate_budget_range()
        self.version += 1
        self.updated_at = utc_now()

    def _validate_budget_range(self) -> None:
        if self.minimum_budget is not None and self.minimum_budget < Money(0):
            raise WorkspaceError("minimum_budget must not be negative")
        if self.maximum_budget is not None and self.maximum_budget < Money(0):
            raise WorkspaceError("maximum_budget must not be negative")
        if (
            self.minimum_budget is not None
            and self.maximum_budget is not None
            and self.minimum_budget > self.maximum_budget
        ):
            raise WorkspaceError("minimum_budget must not exceed maximum_budget")

    @staticmethod
    def _coerce_money(amount) -> Money:
        if isinstance(amount, Money):
            return amount
        if isinstance(amount, float):
            return Money(str(amount))
        return Money(amount)

    @staticmethod
    def _validate_title(title: str) -> None:
        if not isinstance(title, str) or not title.strip():
            raise WorkspaceError("Requirement title must not be blank")
        if len(title) > MAX_TITLE_LENGTH:
            raise WorkspaceError(
                f"Requirement title must not exceed {MAX_TITLE_LENGTH} characters"
            )


@dataclass
class EventTimelineItem:
    """A scheduled item on the event timeline."""

    id: uuid.UUID
    event_id: uuid.UUID
    stage_id: uuid.UUID | None = None
    title: str = ""
    scheduled_at: datetime | None = None
    location: str = ""
    description: str = ""
    status: TimelineItemStatus = TimelineItemStatus.PLANNED
    order: int = 0
    version: int = 1
    created_at: datetime = field(default_factory=utc_now)
    updated_at: datetime = field(default_factory=utc_now)

    def __post_init__(self) -> None:
        self.status = _coerce_to_enum(TimelineItemStatus, self.status)
        self._validate_title(self.title)

    def transition_status(self, new_status: TimelineItemStatus) -> None:
        """Validate and apply a status transition."""
        new_status = _coerce_to_enum(TimelineItemStatus, new_status)
        validate_status_transition(
            TimelineItemStatus, self.status.value, new_status.value
        )
        self.status = new_status
        self.version += 1
        self.updated_at = utc_now()

    def schedule(self, at: datetime) -> None:
        """Set the scheduled time."""
        self.scheduled_at = at
        self.version += 1
        self.updated_at = utc_now()

    @staticmethod
    def _validate_title(title: str) -> None:
        if not isinstance(title, str) or not title.strip():
            raise WorkspaceError("Timeline item title must not be blank")
        if len(title) > MAX_TITLE_LENGTH:
            raise WorkspaceError(
                f"Timeline item title must not exceed {MAX_TITLE_LENGTH} characters"
            )


@dataclass
class EventDocument:
    """A document attachment within the workspace."""

    id: uuid.UUID
    event_id: uuid.UUID
    stage_id: uuid.UUID | None = None
    title: str = ""
    document_type: str = ""
    file_url: str = ""
    notes: str = ""
    version: int = 1
    created_at: datetime = field(default_factory=utc_now)
    updated_at: datetime = field(default_factory=utc_now)

    def __post_init__(self) -> None:
        if self.file_url:
            self._validate_file_url(self.file_url)

    @staticmethod
    def _validate_file_url(url: str) -> None:
        """Reject URLs with non-allowed schemes (SSRF / XSS prevention).

        Allows ``https`` only by default.  Configure ``_ALLOWED_URL_HOSTS``
        to restrict to your own storage domain in production.
        """
        try:
            parsed = urlparse(url)
        except Exception as exc:
            raise InvalidDocumentURL(f"Invalid URL: {exc}") from exc

        if parsed.scheme not in _ALLOWED_URL_SCHEMES:
            raise InvalidDocumentURL(
                f"URL scheme '{parsed.scheme or '(empty)'}' is not allowed. "
                f"Permitted: {sorted(_ALLOWED_URL_SCHEMES)}"
            )
        if _ALLOWED_URL_HOSTS is not None and parsed.hostname not in _ALLOWED_URL_HOSTS:
            raise InvalidDocumentURL(
                f"URL host '{parsed.hostname}' is not in the allowed list"
            )
        if len(url) > 2048:
            raise InvalidDocumentURL("Document URL must not exceed 2048 characters")


@dataclass
class EventQuestionAnswer:
    """A question-answer pair within a workspace stage."""

    id: uuid.UUID
    event_id: uuid.UUID
    stage_id: uuid.UUID
    question: str = ""
    answer: str | None = None
    version: int = 1
    created_at: datetime = field(default_factory=utc_now)
    updated_at: datetime = field(default_factory=utc_now)

    def record_answer(self, answer: str | None) -> None:
        """Record or update the answer."""
        self.answer = answer
        self.version += 1
        self.updated_at = utc_now()


# ── Optimistic locking helper ──────────────────────────────────────


def check_version(entity, expected_version: int) -> None:
    """Raise ConcurrencyConflict if the entity version doesn't match."""
    if entity.version != expected_version:
        raise ConcurrencyConflict(
            f"Version conflict on {type(entity).__name__} "
            f"(expected {expected_version}, got {entity.version}). "
            "The item was modified by another user. Please refresh and try again."
        )
