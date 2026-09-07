"""Django ORM implementation of IVendorAssignmentRepository."""

import uuid

from django.db import IntegrityError

from domain.events.event.vendor_assignment import (
    DuplicateVendorAssignment,
    EventVendorAssignment,
    VendorAssignmentNotFound,
    VendorAssignmentStatus,
)
from domain.events.event.vendor_assignment_interfaces import IVendorAssignmentRepository
from infrastructure.events.models import EventVendorAssignment as DjangoAssignment


# Map legacy status values for backward compatibility.
_STATUS_MAP = {
    "cancelled": VendorAssignmentStatus.REJECTED,
}


class VendorAssignmentRepository(IVendorAssignmentRepository):
    def get_by_id(self, assignment_id: uuid.UUID) -> EventVendorAssignment | None:
        try:
            obj = DjangoAssignment.objects.select_related("vendor").get(id=assignment_id)
            return self._to_domain(obj)
        except DjangoAssignment.DoesNotExist:
            return None

    def get_by_event_and_vendor(
        self, event_id: uuid.UUID, vendor_id: uuid.UUID
    ) -> EventVendorAssignment | None:
        try:
            obj = DjangoAssignment.objects.select_related("vendor").get(
                event_id=event_id, vendor_id=vendor_id
            )
            return self._to_domain(obj)
        except DjangoAssignment.DoesNotExist:
            return None

    def list_by_event(self, event_id: uuid.UUID) -> list[EventVendorAssignment]:
        qs = DjangoAssignment.objects.select_related("vendor").filter(
            event_id=event_id
        ).order_by("-created_at")
        return [self._to_domain(obj) for obj in qs]

    def count_distinct_vendors_by_planner(self, planner_id: uuid.UUID) -> int:
        """Count distinct vendors assigned to events owned by the planner."""
        from infrastructure.events.models import Event

        return (
            DjangoAssignment.objects.filter(
                event__planner_id=planner_id,
                event__is_deleted=False,
            )
            .values("vendor_id")
            .distinct()
            .count()
        )

    def count_by_events(self, event_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
        """Batch-count vendor assignments for a list of event IDs."""
        from django.db.models import Count

        if not event_ids:
            return {}
        rows = (
            DjangoAssignment.objects.filter(event_id__in=event_ids)
            .values("event_id")
            .annotate(vendor_count=Count("id"))
        )
        return {row["event_id"]: row["vendor_count"] for row in rows}

    def save(self, assignment: EventVendorAssignment) -> EventVendorAssignment:
        try:
            obj = DjangoAssignment.objects.select_related("vendor").get(id=assignment.id)
        except DjangoAssignment.DoesNotExist:
            obj = DjangoAssignment(id=assignment.id)

        obj.event_id = assignment.event_id
        obj.vendor_id = assignment.vendor_id
        obj.status = assignment.status.value
        obj.notes = assignment.notes
        try:
            obj.save()
        except IntegrityError:
            raise DuplicateVendorAssignment(
                f"Vendor {assignment.vendor_id} is already assigned to event {assignment.event_id}."
            )
        # Re-fetch with select_related to populate vendor display fields.
        # The initial save() may not have the vendor relation hydrated
        # (for new objects, vendor_id was just set, not the FK object).
        try:
            obj = DjangoAssignment.objects.select_related("vendor").get(id=obj.id)
        except DjangoAssignment.DoesNotExist:
            pass
        return self._to_domain(obj)

    def delete(self, assignment_id: uuid.UUID) -> None:
        deleted_count = DjangoAssignment.objects.filter(id=assignment_id).delete()[0]
        if deleted_count == 0:
            raise VendorAssignmentNotFound(
                f"Vendor assignment {assignment_id} not found."
            )

    def _to_domain(self, model: DjangoAssignment) -> EventVendorAssignment:
        status_str = model.status
        status = _STATUS_MAP.get(status_str, VendorAssignmentStatus(status_str))
        # Populate vendor display fields from the hydrated relation.
        # select_related('vendor') must be called in the queryset that
        # produced *model* for this to be efficient.
        vendor = getattr(model, "vendor", None)
        return EventVendorAssignment(
            id=model.id,
            event_id=model.event_id,
            vendor_id=model.vendor_id,
            status=status,
            notes=model.notes,
            created_at=model.created_at,
            updated_at=model.updated_at,
            vendor_business_name=getattr(vendor, "business_name", "") if vendor else "",
            vendor_category=getattr(vendor, "category", "") if vendor else "",
            vendor_service_area=getattr(vendor, "service_area", "") if vendor else "",
        )
