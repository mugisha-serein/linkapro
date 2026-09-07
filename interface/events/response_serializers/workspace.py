"""Workspace response serialization."""
from django.conf import settings as django_settings


def serialize_activity(item):
    return {
        "id": str(item.id),
        "action": item.action,
        "entity_type": item.entity_type,
        "entity_id": str(item.entity_id) if item.entity_id else None,
        "details": item.details,
        "actor_name": " ".join(
            filter(None, (item.actor.first_name, item.actor.last_name))
        ).strip()
        if item.actor
        else None,
        "created_at": item.created_at.isoformat(),
    }


def serialize_vendor(vendor, package=None):
    """Serialize a vendor for API responses.

    Args:
        vendor: A VendorProfile model instance.
        package: Optional pre-fetched ServicePackage instance. If not provided,
                 falls back to None (no package data).
    """
    return {
        "id": str(vendor.id),
        "business_name": vendor.business_name,
        "category": vendor.category,
        "service_area": vendor.service_area,
        "starting_price": str(package.price) if package else None,
        "currency": package.currency
        if package
        else getattr(django_settings, "DEFAULT_CURRENCY", "RWF"),
    }
