"""Vendor recommendation scoring for the event-planning workspace.

Computes a composite relevance score for each candidate vendor based on:

* **Category match** (0-30 pts) — exact category match with the requirement.
* **Location match** (0-25 pts) — service area contains the event venue.
* **Budget fit** (0-25 pts) — starting price fits within the requirement budget.
* **Rating** (0-15 pts) — average marketplace rating.
* **Profile completeness** (0-5 pts) — complete profile scores higher.

Scores are normalised to 0-100 and vendors are ranked descending.
"""

from __future__ import annotations

from dataclasses import dataclass

from interface.events.models import EventVendorRequirement
from interface.vendors.models import ServicePackage, VendorProfile


@dataclass(frozen=True)
class VendorScore:
    vendor_id: object
    total: float
    category: float
    location: float
    budget: float
    rating: float
    completeness: float


# ---------------------------------------------------------------------------
# Weight constants (must sum to 100)
# ---------------------------------------------------------------------------
W_CATEGORY = 30
W_LOCATION = 25
W_BUDGET = 25
W_RATING = 15
W_COMPLETENESS = 5


def _score_category(
    vendor: VendorProfile, requirement: EventVendorRequirement | None
) -> float:
    """Exact category match = full points; partial = 0."""
    if requirement is None:
        return W_CATEGORY  # no requirement → no penalty
    if vendor.category == requirement.category:
        return W_CATEGORY
    return 0.0


def _score_location(vendor: VendorProfile, event_venue: str | None) -> float:
    """Full points if service_area contains the venue city; half if any overlap."""
    if not event_venue:
        return W_LOCATION  # no venue → no penalty
    venue_lower = event_venue.lower()
    area_lower = (vendor.service_area or "").lower()
    if not area_lower:
        return 0.0
    # Exact city match (first segment before comma)
    venue_city = venue_lower.split(",")[0].strip()
    if venue_city and venue_city in area_lower:
        return W_LOCATION
    # Partial overlap
    venue_words = set(venue_lower.split())
    area_words = set(area_lower.split())
    if venue_words & area_words:
        return W_LOCATION * 0.5
    return 0.0


def _score_budget(
    vendor: VendorProfile,
    requirement: EventVendorRequirement | None,
) -> float:
    """Score based on how well the vendor's starting price fits the budget."""
    if requirement is None or requirement.maximum_budget is None:
        return W_BUDGET  # no budget constraint → full points

    budget = float(requirement.maximum_budget)
    if budget <= 0:
        return 0.0

    package = (
        vendor.packages.filter(
            is_deleted=False,
            is_active=True,
            approval_status=ServicePackage.ApprovalStatus.APPROVED,
        )
        .order_by("price")
        .first()
    )
    if package is None:
        return 0.0

    price = float(package.price)
    if price <= 0:
        return W_BUDGET  # free → perfect fit

    ratio = price / budget
    if ratio <= 1.0:
        # Under budget: score越高 as price approaches budget (best value).
        # Sweet spot is 0.5-0.9 of budget.
        if ratio >= 0.5:
            return W_BUDGET
        return W_BUDGET * (0.5 + ratio)
    # Over budget: penalise proportionally.
    over = ratio - 1.0
    return max(0.0, W_BUDGET * (1.0 - over))


def _score_rating(vendor: VendorProfile) -> float:
    """Fetch rating from the marketplace stats (best-effort)."""
    try:
        from interface.vendors.vendor_view_common import _get_public_marketplace_stats

        stats = _get_public_marketplace_stats(vendor.id)
        avg = stats.get("average_rating", 0)
    except Exception:  # noqa: BLE001
        avg = 0
    # Normalise 0-5 star rating to 0-1.
    normalised = min(max(float(avg), 0.0), 5.0) / 5.0
    return W_RATING * normalised


def _score_completeness(vendor: VendorProfile) -> float:
    """Complete profile = full points; missing fields = partial."""
    required = set(VendorProfile.required_profile_fields())
    if not required:
        return W_COMPLETENESS
    filled = sum(1 for f in required if getattr(vendor, f, None))
    return W_COMPLETENESS * (filled / len(required))


def score_vendors(
    vendors: list[VendorProfile],
    event_venue: str | None,
    requirement: EventVendorRequirement | None,
) -> list[VendorScore]:
    """Score and rank a list of vendors.

    Returns a list of :class:`VendorScore` sorted by total score descending.
    """
    scores: list[VendorScore] = []
    for v in vendors:
        cat = _score_category(v, requirement)
        loc = _score_location(v, event_venue)
        bud = _score_budget(v, requirement)
        rat = _score_rating(v)
        comp = _score_completeness(v)
        total = cat + loc + bud + rat + comp
        scores.append(
            VendorScore(
                vendor_id=v.id,
                total=round(total, 2),
                category=round(cat, 2),
                location=round(loc, 2),
                budget=round(bud, 2),
                rating=round(rat, 2),
                completeness=round(comp, 2),
            )
        )
    scores.sort(key=lambda s: s.total, reverse=True)
    return scores
