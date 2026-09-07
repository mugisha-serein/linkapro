"""Vendor assignment response serialization."""


def serialize_event_vendor_assignment(assignment):
    """Serialize a vendor assignment for API responses.

    Accepts either a Django ORM model (with select_related('vendor'))
    or a domain EventVendorAssignment entity (with vendor display fields
    populated by the repository hydration).
    """
    # Support both ORM models and domain entities.
    vendor = getattr(assignment, "vendor", None)
    if vendor is not None:
        # Django ORM model path
        business_name = getattr(vendor, "business_name", "")
        category = getattr(vendor, "category", "")
        service_area = getattr(vendor, "service_area", "")
    else:
        # Domain entity path — vendor display fields populated by repository
        business_name = getattr(assignment, "vendor_business_name", "")
        category = getattr(assignment, "vendor_category", "")
        service_area = getattr(assignment, "vendor_service_area", "")
    return {
        "id": str(assignment.id),
        "event_id": str(assignment.event_id),
        "vendor_id": str(assignment.vendor_id),
        "business_name": business_name,
        "vendor_name": business_name,
        "category": category,
        "service_area": service_area,
        "status": assignment.status,
        "notes": assignment.notes,
        "created_at": assignment.created_at.isoformat()
        if assignment.created_at
        else None,
        "updated_at": assignment.updated_at.isoformat()
        if assignment.updated_at
        else None,
    }
