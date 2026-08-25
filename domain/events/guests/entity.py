import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime

from domain.events.guests.errors import InvalidGuestEntry
from domain.events.guests.value_objects import DietaryRestriction, RSVPStatus
from domain.shared.utils import utc_now

# ── Constants ──────────────────────────────────────────────────────

MAX_NAME_LENGTH = 150
MAX_PHONE_LENGTH = 20
MAX_TABLE_ASSIGNMENT_LENGTH = 50
MAX_NOTES_LENGTH = 5000

# Fields whose direct assignment is blocked after construction.
# All mutations must go through sanctioned domain methods.
_IMMUTABLE_AFTER_CREATE: frozenset[str] = frozenset({"id", "event_id"})
_LIFECYCLE_GUARDED: frozenset[str] = frozenset({"rsvp_status"})
_GUARDED_FIELDS: frozenset[str] = _IMMUTABLE_AFTER_CREATE | _LIFECYCLE_GUARDED

# RFC-lite email pattern — validates structure without being overly strict.
_EMAIL_RE = re.compile(r"^[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}$")

# Characters that must never appear in email fields (CRLF injection vector).
_CONTROL_CHARS = frozenset({"\r", "\n", "\0"})

# Permissive phone pattern: digits, +, -, spaces, parens, max bounded.
_PHONE_RE = re.compile(r"^[+\d\s\-()]{1,20}$")


def _deduplicate_ordered(items: list) -> list:
    """Remove duplicates while preserving insertion order."""
    seen: set = set()
    result: list = []
    for item in items:
        if item not in seen:
            seen.add(item)
            result.append(item)
    return result


@dataclass
class GuestEntry:
    """Guest in the guest list."""

    id: uuid.UUID
    event_id: uuid.UUID
    full_name: str
    email: str | None = None
    phone: str | None = None
    rsvp_status: RSVPStatus = RSVPStatus.PENDING
    dietary_restrictions: list[DietaryRestriction] = field(default_factory=list)
    plus_one: bool = False
    table_assignment: str | None = None
    notes: str | None = None
    created_at: datetime = field(default_factory=utc_now)
    updated_at: datetime = field(default_factory=utc_now)

    def __post_init__(self) -> None:
        self._validate_full_name(self.full_name)
        if self.email is not None:
            self._validate_email(self.email)
        if self.phone is not None:
            self._validate_phone(self.phone)
        if self.table_assignment is not None:
            self._validate_table_assignment(self.table_assignment)
        if self.notes is not None:
            self._validate_notes(self.notes)
        # Deduplicate dietary restrictions (preserve order).
        self.dietary_restrictions = _deduplicate_ordered(self.dietary_restrictions)
        # Mark construction as complete — __setattr__ guards activate now.
        object.__setattr__(self, "_constructed", True)

    def __setattr__(self, name: str, value: object) -> None:
        """Prevent direct mutation of guarded fields after construction.

        During construction (``__post_init__`` not yet called), all
        assignments are allowed so the dataclass ``__init__`` can populate
        fields.  After construction, guarded fields can only be changed
        through explicit domain operations.
        """
        if not getattr(self, "_constructed", False) or name not in _GUARDED_FIELDS:
            super().__setattr__(name, value)
            return

        if name in _IMMUTABLE_AFTER_CREATE:
            raise InvalidGuestEntry(
                f"Cannot directly set '{name}'. "
                "Identity fields are immutable after creation."
            )
        if name in _LIFECYCLE_GUARDED:
            raise InvalidGuestEntry(
                f"Cannot directly set '{name}'. "
                "Use update_rsvp() instead."
            )

    def update_rsvp(self, status: RSVPStatus) -> None:
        if not isinstance(status, RSVPStatus):
            raise InvalidGuestEntry(
                f"RSVP status must be a valid RSVPStatus enum value, "
                f"got {type(status).__name__}"
            )
        object.__setattr__(self, "rsvp_status", status)
        object.__setattr__(self, "updated_at", utc_now())

    def assign_table(self, table_name: str) -> None:
        if not isinstance(table_name, str) or not table_name.strip():
            raise InvalidGuestEntry("Table assignment must not be blank")
        self._validate_table_assignment(table_name)
        object.__setattr__(self, "table_assignment", table_name)
        object.__setattr__(self, "updated_at", utc_now())

    def update_dietary_restrictions(
        self, restrictions: list[DietaryRestriction]
    ) -> None:
        """Replace dietary restrictions with deduplication.

        Direct assignment bypasses deduplication — always use this method.
        """
        deduplicated = _deduplicate_ordered(restrictions)
        object.__setattr__(self, "dietary_restrictions", deduplicated)
        object.__setattr__(self, "updated_at", utc_now())

    def set_plus_one(self, value: bool) -> None:
        """Set the plus-one flag."""
        object.__setattr__(self, "plus_one", value)
        object.__setattr__(self, "updated_at", utc_now())

    def update_notes(self, notes: str | None) -> None:
        """Update notes with length validation."""
        if notes is not None:
            self._validate_notes(notes)
        object.__setattr__(self, "notes", notes)
        object.__setattr__(self, "updated_at", utc_now())

    def update_contact(
        self,
        full_name: str | None = None,
        email: str | None = None,
        phone: str | None = None,
    ) -> None:
        changed = False
        if full_name is not None:
            self._validate_full_name(full_name)
            object.__setattr__(self, "full_name", full_name)
            changed = True
        if email is not None:
            self._validate_email(email)
            object.__setattr__(self, "email", email)
            changed = True
        if phone is not None:
            self._validate_phone(phone)
            object.__setattr__(self, "phone", phone)
            changed = True
        if changed:
            object.__setattr__(self, "updated_at", utc_now())

    def anonymize(self) -> None:
        """Strip PII for right-to-erasure / post-event data minimization."""
        object.__setattr__(self, "full_name", "Redacted")
        object.__setattr__(self, "email", None)
        object.__setattr__(self, "phone", None)
        object.__setattr__(self, "notes", None)
        object.__setattr__(self, "updated_at", utc_now())

    # ── Validators ───────────────────────────────────────────────────

    @staticmethod
    def _validate_full_name(full_name: str) -> None:
        if not isinstance(full_name, str) or not full_name.strip():
            raise InvalidGuestEntry("Guest full name must not be blank")
        if len(full_name) > MAX_NAME_LENGTH:
            raise InvalidGuestEntry(
                f"Guest full name must not exceed {MAX_NAME_LENGTH} characters"
            )

    @staticmethod
    def _validate_email(email: str) -> None:
        # Reject control characters (CRLF injection vector) — this is the
        # critical check; regex format validation is secondary.
        for ch in _CONTROL_CHARS:
            if ch in email:
                raise InvalidGuestEntry(
                    "Email address contains illegal control characters"
                )
        if not _EMAIL_RE.match(email):
            raise InvalidGuestEntry("Email address format is invalid")
        if len(email) > 254:  # RFC 5321
            raise InvalidGuestEntry("Email address is too long")

    @staticmethod
    def _validate_phone(phone: str) -> None:
        if not _PHONE_RE.match(phone):
            raise InvalidGuestEntry(
                "Phone number may only contain digits, +, -, spaces, and parentheses"
            )

    @staticmethod
    def _validate_table_assignment(table: str) -> None:
        if len(table) > MAX_TABLE_ASSIGNMENT_LENGTH:
            raise InvalidGuestEntry(
                f"Table assignment must not exceed {MAX_TABLE_ASSIGNMENT_LENGTH} characters"
            )

    @staticmethod
    def _validate_notes(notes: str) -> None:
        if len(notes) > MAX_NOTES_LENGTH:
            raise InvalidGuestEntry(
                f"Notes must not exceed {MAX_NOTES_LENGTH} characters"
            )
