import uuid
from dataclasses import dataclass, field
from datetime import date, datetime

from domain.events.checklists.errors import (
    ChecklistCompletedError,
    ChecklistNotDeletable,
    ChecklistNotEditable,
    InvalidChecklistDueDate,
    InvalidChecklistItem,
)
from domain.events.checklists.value_objects import (
    ChecklistCategory,
    ChecklistPriority,
    ChecklistStatus,
    DEFAULT_PRIORITY,
    validate_checklist_transition,
)
from domain.shared.utils import utc_now

# ── Constants ──────────────────────────────────────────────────────

MAX_CHECKLIST_NAME_LENGTH = 200


@dataclass
class Checklist:
    """A checklist/task associated with an event.

    Lifecycle:
        PENDING  → COMPLETED   (explicit user action)
        PENDING  → OVERDUE     (automatic when due_date passes)
        OVERDUE  → COMPLETED   (explicit user action)
        COMPLETED is terminal.
    """

    id: uuid.UUID
    event_id: uuid.UUID
    name: str
    due_date: date = field(repr=False)  # Required, no default
    priority: ChecklistPriority = DEFAULT_PRIORITY
    assigned_to: str | None = None
    category: ChecklistCategory = ChecklistCategory.OTHER
    status: ChecklistStatus = ChecklistStatus.PENDING
    completed_at: datetime | None = None
    completed_by: uuid.UUID | None = None
    is_deleted: bool = False
    deleted_at: datetime | None = None
    created_at: datetime = field(default_factory=utc_now)
    updated_at: datetime = field(default_factory=utc_now)
    _from_database: bool = field(default=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        self._validate_name(self.name)
        # On creation (not hydration), reject past due dates.
        # _from_database=True skips past-date validation for existing records.
        self._validate_due_date(self.due_date, creation=not self._from_database)

    # ── Lifecycle operations ───────────────────────────────────────

    def complete(self, actor_id: uuid.UUID) -> None:
        """Mark this checklist as COMPLETED.

        Allowed transitions:
            PENDING  → COMPLETED
            OVERDUE  → COMPLETED

        COMPLETED is terminal — no further transitions.
        """
        if self.status == ChecklistStatus.COMPLETED:
            raise ChecklistCompletedError(
                "Cannot complete an already-completed checklist."
            )
        validate_checklist_transition(self.status, ChecklistStatus.COMPLETED)
        self.status = ChecklistStatus.COMPLETED
        self.completed_at = utc_now()
        self.completed_by = actor_id
        self.updated_at = utc_now()

    def mark_overdue(self) -> None:
        """Mark this checklist as OVERDUE (background job operation).

        Allowed transitions:
            PENDING → OVERDUE

        Idempotent: calling on an already-overdue checklist is a no-op.
        Never transitions COMPLETED checklists.
        """
        if self.status == ChecklistStatus.OVERDUE:
            return  # Already overdue — idempotent
        if self.status == ChecklistStatus.COMPLETED:
            return  # Never mark completed as overdue — idempotent
        validate_checklist_transition(self.status, ChecklistStatus.OVERDUE)
        self.status = ChecklistStatus.OVERDUE
        self.updated_at = utc_now()

    def soft_delete(self) -> None:
        """Soft-delete this checklist.

        Only unfinished (PENDING or OVERDUE) checklists can be deleted.
        COMPLETED checklists cannot be deleted.
        """
        if self.is_deleted:
            return  # Already deleted — idempotent
        if self.status == ChecklistStatus.COMPLETED:
            raise ChecklistNotDeletable(
                "Cannot delete a completed checklist."
            )
        self.is_deleted = True
        self.deleted_at = utc_now()
        self.updated_at = utc_now()

    # ── Edit operations ────────────────────────────────────────────

    def rename(self, new_name: str) -> None:
        self._assert_not_completed("rename")
        self._validate_name(new_name)
        self.name = new_name
        self.updated_at = utc_now()

    def update_metadata(
        self,
        due_date: date | None = None,
        priority: ChecklistPriority | None = None,
        assigned_to: str | None = None,
        category: ChecklistCategory | None = None,
        name: str | None = None,
    ) -> None:
        """Update checklist metadata.

        If an OVERDUE checklist receives a new valid future due_date,
        it transitions back to PENDING.
        """
        self._assert_not_completed("update")
        changed = False

        if name is not None:
            self._validate_name(name)
            self.name = name
            changed = True

        if due_date is not None:
            self._validate_due_date(due_date, creation=False)
            # Reject past dates on user edits (domain is authoritative)
            today = utc_now().date()
            if due_date < today:
                raise InvalidChecklistDueDate(
                    f"Due date {due_date.isoformat()} is in the past. "
                    f"The earliest allowed date is {today.isoformat()} (today)."
                )
            self.due_date = due_date
            changed = True
            # OVERDUE → PENDING when due_date is moved to today or future
            if (
                self.status == ChecklistStatus.OVERDUE
                and due_date >= today
            ):
                validate_checklist_transition(
                    self.status, ChecklistStatus.PENDING
                )
                self.status = ChecklistStatus.PENDING

        if priority is not None:
            if not isinstance(priority, ChecklistPriority):
                raise InvalidChecklistItem(
                    f"Priority must be a valid ChecklistPriority, "
                    f"got {type(priority).__name__}"
                )
            self.priority = priority
            changed = True

        if assigned_to is not None:
            self.assigned_to = assigned_to
            changed = True

        if category is not None:
            if not isinstance(category, ChecklistCategory):
                raise InvalidChecklistItem(
                    f"Category must be a valid ChecklistCategory, "
                    f"got {type(category).__name__}"
                )
            self.category = category
            changed = True

        if changed:
            self.updated_at = utc_now()

    # ── Query helpers ──────────────────────────────────────────────

    @property
    def is_mutable(self) -> bool:
        """True if the checklist can be modified (not completed, not deleted)."""
        return (
            self.status != ChecklistStatus.COMPLETED
            and not self.is_deleted
        )

    @property
    def is_overdue(self) -> bool:
        """True if status is OVERDUE."""
        return self.status == ChecklistStatus.OVERDUE

    @property
    def is_completed(self) -> bool:
        """True if status is COMPLETED."""
        return self.status == ChecklistStatus.COMPLETED

    # ── Internal guards ────────────────────────────────────────────

    def _assert_not_completed(self, operation: str) -> None:
        if self.status == ChecklistStatus.COMPLETED:
            raise ChecklistCompletedError(
                f"Cannot {operation} a completed checklist."
            )

    # ── Validators ─────────────────────────────────────────────────

    @staticmethod
    def _validate_name(name: str) -> None:
        if not isinstance(name, str) or not name.strip():
            raise InvalidChecklistItem("Checklist name must not be blank")
        if len(name) > MAX_CHECKLIST_NAME_LENGTH:
            raise InvalidChecklistItem(
                f"Checklist name must not exceed {MAX_CHECKLIST_NAME_LENGTH} characters"
            )

    @staticmethod
    def _validate_due_date(due_date: date | None, creation: bool = True) -> None:
        """Validate due_date.

        On creation: due_date is REQUIRED and must be today or future.
        On update: must be a valid date (past allowed for historical records).
        """
        if due_date is None:
            if creation:
                raise InvalidChecklistDueDate("Due date is required.")
            return  # None allowed during hydration of existing records

        if isinstance(due_date, datetime):
            raise InvalidChecklistDueDate("Due date must be a date, not a datetime.")

        if not isinstance(due_date, date):
            raise InvalidChecklistDueDate(
                f"Due date must be a date, got {type(due_date).__name__}."
            )

        if creation:
            today = utc_now().date()
            if due_date < today:
                raise InvalidChecklistDueDate(
                    f"Due date {due_date.isoformat()} is in the past. "
                    f"The earliest allowed date is {today.isoformat()} (today)."
                )
