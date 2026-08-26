"""Deterministic system-side category assignment.

Resolves a ChecklistCategory based on the checklist name/title and
optional event context. This is a pure domain policy — no external APIs,
no randomness, no NLP.

Rules:
- If a valid user-provided category is supplied, use it.
- If omitted, derive from keyword analysis of the name.
- If no confident match, use the domain's existing fallback (OTHER).
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from domain.events.checklists.value_objects import ChecklistCategory

if TYPE_CHECKING:
    pass

# Keyword → category mapping, ordered by specificity.
# Each pattern is a compiled regex applied to the lowercased checklist name.
_CATEGORY_PATTERNS: list[tuple[re.Pattern[str], ChecklistCategory]] = [
    # Venue
    (re.compile(r"\b(venue|ceremony\s+location|reception\s+hall|banquet)\b", re.I), ChecklistCategory.VENUE),
    (re.compile(r"\b(book\s+.*venue|reserve\s+.*hall|book\s+wedding\s+venue)\b", re.I), ChecklistCategory.VENUE),
    (re.compile(r"\b(site|location)\s+(visit|scout\w*|visit)\b", re.I), ChecklistCategory.VENUE),
    # Catering
    (re.compile(r"\b(cater(?:er)?|catering|menu|food|meal|dinner|lunch|buffet|banquet\s+food)\b", re.I), ChecklistCategory.CATERING),
    (re.compile(r"\b(taste\s*test|menu\s+selection|dietary)\b", re.I), ChecklistCategory.CATERING),
    # Photography
    (re.compile(r"\b(photograph|photo|camera|videograph|video\s+crew|shoot|portrait|album)\b", re.I), ChecklistCategory.PHOTOGRAPHY),
    (re.compile(r"\b(photographer|videographer)\b", re.I), ChecklistCategory.PHOTOGRAPHY),
    # Decor
    (re.compile(r"\b(decor(?:ation)?s?|flower|floral|centerpiece|lighting)\b", re.I), ChecklistCategory.DECOR),
    # Entertainment
    (re.compile(r"\b(entertain|music|dj|band|perform|dancer|mc|emcee|karaoke)\b", re.I), ChecklistCategory.ENTERTAINMENT),
    (re.compile(r"\b(playlist|playlist|sound\s+system|speaker)\b", re.I), ChecklistCategory.ENTERTAINMENT),
    # Transportation
    (re.compile(r"\b(transport|car\s+rent\w*|limo|shuttle|parking|valet|driver)\b", re.I), ChecklistCategory.TRANSPORTATION),
    # Guest management
    (re.compile(r"\b(guest|invitat(?:ion)?s?|invit(?:e|ed|ing)?|rsvp\w*|seating|table\s+assign\w*|attendee|headcount)\b", re.I), ChecklistCategory.GUEST_MANAGEMENT),
    # Finance / Budget
    (re.compile(r"\b(budget|financ|cost|pay|invoice|deposit|payment|expense|receipt|reimburs)\b", re.I), ChecklistCategory.FINANCE),
    (re.compile(r"\b(pay\s+.*vendor|settle\s+budget)\b", re.I), ChecklistCategory.FINANCE),
    # Logistics
    (re.compile(r"\b(logistic\w*|schedule|timeline|coordinat\w*|rehearsal|setup|teardown|cleanup)\b", re.I), ChecklistCategory.LOGISTICS),
    (re.compile(r"\b(confirm\s+timeline|plan\s+timeline|schedule\s+event)\b", re.I), ChecklistCategory.LOGISTICS),
]


def resolve_category(name: str, provided_category: str | None = None) -> ChecklistCategory:
    """Determine the checklist category from the name or explicit category.

    Parameters
    ----------
    name:
        The checklist task name/title.
    provided_category:
        An explicit category string from the user, or None.

    Returns
    -------
    ChecklistCategory
        The resolved category. Falls back to OTHER if no pattern matches.
    """
    # If a valid category was explicitly provided, use it directly.
    if provided_category is not None:
        try:
            return ChecklistCategory(provided_category)
        except ValueError:
            pass  # Invalid category provided — fall through to auto-resolve.

    # Deterministic keyword-based resolution.
    normalized = name.strip()
    if not normalized:
        return ChecklistCategory.OTHER

    for pattern, category in _CATEGORY_PATTERNS:
        if pattern.search(normalized):
            return category

    return ChecklistCategory.OTHER
