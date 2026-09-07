"""Event repository — Django ORM implementation."""

import logging
import uuid
from datetime import date

from django.conf import settings as django_settings
from django.core.exceptions import ObjectDoesNotExist
from django.utils import timezone

from domain.events.event.entity import Event as DomainEvent
from domain.events.event.interfaces import IEventRepository
from domain.events.event.status import EventStatus
from domain.events.event.value_objects import EventType
from domain.events.shared.money import Money
from infrastructure.events.models import Event as DjangoEvent

logger = logging.getLogger(__name__)


# Legacy status mapping: 'draft' in the database → ACTIVE in the domain.
# Historical events created before the DRAFT removal are hydrated as ACTIVE.
_STATUS_MAP: dict[str, EventStatus] = {
    "draft": EventStatus.ACTIVE,
}


class EventRepository(IEventRepository):
    def get_by_id(self, event_id: uuid.UUID) -> DomainEvent | None:
        try:
            event = DjangoEvent.objects.select_related("planner").get(id=event_id)
            return self._to_domain(event)
        except ObjectDoesNotExist:
            return None

    def list_by_planner(self, planner_id: uuid.UUID) -> list[DomainEvent]:
        events = DjangoEvent.objects.filter(
            planner_id=planner_id, is_deleted=False
        ).select_related("planner")
        return [self._to_domain(e) for e in events]

    def list_active_due_events(self, due_date: date) -> list[DomainEvent]:
        """Return ACTIVE events whose event_date <= due_date."""
        events = DjangoEvent.objects.filter(
            status=EventStatus.ACTIVE.value,
            event_date__lte=due_date,
            is_deleted=False,
        ).select_related("planner")
        return [self._to_domain(e) for e in events]

    def save(self, domain_event: DomainEvent) -> DomainEvent:
        try:
            django_event = DjangoEvent.objects.get(id=domain_event.id)
        except DjangoEvent.DoesNotExist:
            django_event = DjangoEvent(id=domain_event.id)

        django_event.planner_id = domain_event.planner_id
        django_event.name = domain_event.name
        django_event.event_type = domain_event.event_type.value
        django_event.event_date = domain_event.event_date
        django_event.venue = domain_event.venue
        django_event.country = domain_event.country or getattr(
            django_settings, "DEFAULT_EVENT_COUNTRY", "Rwanda"
        )
        django_event.currency = domain_event.currency or getattr(
            django_settings, "DEFAULT_CURRENCY", "RWF"
        )
        django_event.expected_guests = domain_event.expected_guests
        django_event.total_budget = domain_event.total_budget.amount
        django_event.status = domain_event.status.value
        django_event.is_deleted = domain_event.is_deleted
        if domain_event.is_deleted and not django_event.deleted_at:
            django_event.deleted_at = timezone.now()
        django_event.save()
        return self._to_domain(django_event)

    def delete(self, event_id: uuid.UUID) -> None:
        """Hard-delete an event. Prefer soft_delete via the domain aggregate."""
        DjangoEvent.objects.filter(id=event_id).delete()

    @staticmethod
    def _safe_event_type(raw: str) -> EventType:
        try:
            return EventType(raw)
        except ValueError:
            logger.warning(
                "Unknown event_type %r in database — falling back to OTHER",
                raw,
            )
            return EventType.OTHER

    @staticmethod
    def _safe_status(raw: str) -> EventStatus:
        """Convert a raw status string to EventStatus.

        Maps legacy 'draft' → ACTIVE. Unknown values fall back to ACTIVE
        with a warning to avoid crashing the entire listing.
        """
        if raw in _STATUS_MAP:
            return _STATUS_MAP[raw]
        try:
            return EventStatus(raw)
        except ValueError:
            logger.warning(
                "Unknown status %r in database — falling back to ACTIVE",
                raw,
            )
            return EventStatus.ACTIVE

    def _to_domain(self, model: DjangoEvent) -> DomainEvent:
        status = self._safe_status(model.status)

        return DomainEvent(
            id=model.id,
            planner_id=model.planner_id,
            name=model.name,
            event_type=self._safe_event_type(model.event_type),
            event_date=model.event_date,
            venue=model.venue,
            country=model.country,
            currency=model.currency,
            expected_guests=model.expected_guests,
            total_budget=Money(str(model.total_budget)),
            created_at=model.created_at,
            updated_at=model.updated_at,
            is_deleted=model.is_deleted,
            status=status,
        )
