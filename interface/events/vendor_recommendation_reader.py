"""Interface implementation of VendorRecommendationReadPort.

This reader lives in Interface (not Infrastructure) because it requires
access to VendorProfile and ServicePackage models which are defined in
``interface.vendors.models``.  This is a pre-existing architectural
decision — the vendor models have not yet been moved to Infrastructure.

The Application layer defines the port; Interface provides this adapter.
"""

from __future__ import annotations

import uuid

from application.events.shared.ports import (
    VendorRecommendationData,
    VendorRecommendationResult,
)


class InterfaceVendorRecommendationReader:
    """Read vendor recommendations from the database.

    Implements ``application.events.shared.ports.VendorRecommendationReadPort``.
    Uses ``interface.vendors.models`` — vendor models live in Interface.
    """

    def get_recommendations(
        self,
        event_id: uuid.UUID,
        *,
        category: str | None = None,
        requirement_id: uuid.UUID | None = None,
    ) -> VendorRecommendationResult:
        from interface.events.models import Event as DjangoEvent, EventVendorRequirement
        from interface.vendors.models import ServicePackage, VendorProfile

        from interface.events.vendor_recommendation_scoring import score_vendors

        try:
            event = DjangoEvent.objects.get(id=event_id)
        except DjangoEvent.DoesNotExist:
            return VendorRecommendationResult(count=0, results=[])

        # Resolve requirement if provided.
        requirement = None
        if requirement_id is not None:
            try:
                requirement = EventVendorRequirement.objects.get(
                    id=requirement_id, event_id=event_id
                )
            except EventVendorRequirement.DoesNotExist:
                return VendorRecommendationResult(count=0, results=[])

        effective_category = category or (
            requirement.category if requirement else None
        )

        # Filter vendors.
        vendors = VendorProfile.objects.filter(status=VendorProfile.Status.APPROVED)
        if effective_category:
            vendors = vendors.filter(category=effective_category)

        location_filtered = vendors
        if event.venue:
            location = event.venue.split(",")[0].strip()
            location_filtered = vendors.filter(service_area__icontains=location)

        if requirement and requirement.maximum_budget is not None:
            budget_filtered = location_filtered.filter(
                packages__is_deleted=False,
                packages__is_active=True,
                packages__approval_status=ServicePackage.ApprovalStatus.APPROVED,
                packages__price__lte=requirement.maximum_budget,
            )
            candidates = (budget_filtered | location_filtered).distinct()
        else:
            candidates = location_filtered if event.venue else vendors

        candidates = candidates.distinct()[:60]
        vendor_list = list(candidates)

        # Score vendors.
        scored = score_vendors(vendor_list, event.venue, requirement)
        vendor_map = {v.id: v for v in vendor_list}

        # Pre-fetch cheapest approved package per vendor.
        package_map: dict = {}
        vendor_ids = [v.id for v in vendor_list]
        if vendor_ids:
            packages = (
                ServicePackage.objects.filter(
                    vendor_id__in=vendor_ids,
                    is_deleted=False,
                    is_active=True,
                    approval_status=ServicePackage.ApprovalStatus.APPROVED,
                )
                .order_by("price")
            )
            for pkg in packages:
                if pkg.vendor_id not in package_map:
                    package_map[pkg.vendor_id] = pkg

        from django.conf import settings as django_settings

        results = []
        for s in scored[:30]:
            v = vendor_map.get(s.vendor_id)
            if v is None:
                continue
            pkg = package_map.get(v.id)
            entry = VendorRecommendationData(
                vendor_id=v.id,
                business_name=v.business_name,
                category=v.category,
                service_area=v.service_area or "",
                starting_price=str(pkg.price) if pkg else None,
                currency=(
                    pkg.currency
                    if pkg
                    else getattr(django_settings, "DEFAULT_CURRENCY", "RWF")
                ),
                score=s.total,
                score_breakdown={
                    "category": s.category,
                    "location": s.location,
                    "budget": s.budget,
                    "rating": s.rating,
                    "completeness": s.completeness,
                },
            )
            results.append(entry)

        return VendorRecommendationResult(count=len(results), results=results)
