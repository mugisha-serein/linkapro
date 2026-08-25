import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from domain.events.timeline.errors import InvalidTimelineRange
from domain.shared.utils import utc_now

# ── Constants ──────────────────────────────────────────────────────

MAX_BLOCK_DURATION = timedelta(days=30)
MAX_TITLE_LENGTH = 200
MAX_DESCRIPTION_LENGTH = 5000
MAX_LOCATION_LENGTH = 300


@dataclass
class TimelineBlock:
    """A block in the event timeline (drag-and-drop)."""

    id: uuid.UUID
    event_id: uuid.UUID
    title: str
    start_time: datetime
    end_time: datetime
    description: str | None = None
    location: str | None = None
    order: int = 0
    created_at: datetime = field(default_factory=utc_now)
    updated_at: datetime = field(default_factory=utc_now)

    def __post_init__(self) -> None:
        self._validate_range(self.start_time, self.end_time)
        self._validate_duration(self.start_time, self.end_time)
        self._validate_tz(self.start_time, "start_time")
        self._validate_tz(self.end_time, "end_time")
        self._validate_title(self.title)

    def reschedule(self, start: datetime, end: datetime) -> None:
        self._validate_range(start, end)
        self._validate_duration(start, end)
        self._validate_tz(start, "start_time")
        self._validate_tz(end, "end_time")
        self.start_time = start
        self.end_time = end
        self.updated_at = utc_now()

    def overlaps_with(self, other: "TimelineBlock") -> bool:
        """Return True if this block's time range overlaps with *other*.

        This is a pure, domain-level predicate intended for use by
        application-layer collection validators so the overlap check
        logic lives in one place rather than being reimplemented per
        call site.
        """
        if self.event_id != other.event_id:
            return False
        return self.start_time < other.end_time and other.start_time < self.end_time

    # ── Validators ───────────────────────────────────────────────────

    @staticmethod
    def _validate_range(start: datetime, end: datetime) -> None:
        if start >= end:
            raise InvalidTimelineRange("End time must be after start time")

    @staticmethod
    def _validate_duration(start: datetime, end: datetime) -> None:
        if end - start > MAX_BLOCK_DURATION:
            raise InvalidTimelineRange(
                f"Timeline block must not exceed {MAX_BLOCK_DURATION.days} days"
            )

    @staticmethod
    def _validate_tz(value: datetime, field_name: str) -> None:
        if value.tzinfo is None:
            raise InvalidTimelineRange(
                f"{field_name} must be a timezone-aware datetime"
            )

    @staticmethod
    def _validate_title(title: str) -> None:
        if not isinstance(title, str) or not title.strip():
            raise InvalidTimelineRange("Timeline block title must not be blank")
        if len(title) > MAX_TITLE_LENGTH:
            raise InvalidTimelineRange(
                f"Title must not exceed {MAX_TITLE_LENGTH} characters"
            )
