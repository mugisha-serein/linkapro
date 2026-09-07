"""Event context serializers — API input validation and command mapping.

This package replaced the monolithic ``serializers.py``.

Sub-modules:
    common              — mass-assignment protection
    event               — Event and EventTypeConfig serializers
    lifecycle           — lifecycle transition and clone serializers
    checklists          — checklist and checklist-item serializers
    budget              — budget line serializers
    guests              — guest serializers
    timeline            — timeline block serializers
    vendor_assignments  — vendor assignment serializers

All imports from the old ``interface.events.serializers`` module continue
to work through this compatibility surface.
"""

# ── Common infrastructure ────────────────────────────────────────
from interface.events.serializers.common import (  # noqa: F401
    PROTECTED_FIELDS,
    _reject_protected_fields,
)

# ── Event serializers ────────────────────────────────────────────
from interface.events.serializers.event import (  # noqa: F401
    CreateEventSerializer,
    CreateEventTypeConfigSerializer,
    EventTypeConfigSerializer,
    UpdateEventSerializer,
    UpdateEventTypeConfigSerializer,
)

# ── Lifecycle serializers ────────────────────────────────────────
from interface.events.serializers.lifecycle import (  # noqa: F401
    ArchiveEventSerializer,
    CancelEventSerializer,
    CloneEventSerializer,
    CompleteEventSerializer,
    DeleteEventSerializer,
    RestoreEventSerializer,
    TransitionEventStatusSerializer,
)

# ── Checklist serializers ────────────────────────────────────────
from interface.events.serializers.checklists import (  # noqa: F401
    AddChecklistItemSerializer,
    CreateChecklistSerializer,
    UpdateChecklistItemSerializer,
    UpdateChecklistSerializer,
)

# ── Budget serializers ───────────────────────────────────────────
from interface.events.serializers.budget import (  # noqa: F401
    AddBudgetLineSerializer,
)

# ── Guest serializers ────────────────────────────────────────────
from interface.events.serializers.guests import (  # noqa: F401
    AddGuestSerializer,
    UpdateGuestSerializer,
)

# ── Timeline serializers ─────────────────────────────────────────
from interface.events.serializers.timeline import (  # noqa: F401
    AddTimelineBlockSerializer,
    UpdateTimelineBlockSerializer,
)

# ── Vendor assignment serializers ────────────────────────────────
from interface.events.serializers.vendor_assignments import (  # noqa: F401
    AddEventVendorAssignmentSerializer,
    UpdateEventVendorAssignmentSerializer,
)
