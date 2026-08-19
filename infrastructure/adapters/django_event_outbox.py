"""Django outbox dispatcher for event-planning domain events."""

from __future__ import annotations

import json
import logging
import uuid
from dataclasses import asdict, is_dataclass

from django.core.serializers.json import DjangoJSONEncoder
from django.db import IntegrityError, transaction

from interface.events.models import EventDomainEventOutbox

logger = logging.getLogger(__name__)


class DjangoEventOutboxDispatcher:
    """Durably insert event-planning domain events and schedule publication.

    Each event is inserted into ``EventDomainEventOutbox`` inside the
    current transaction.  After the transaction commits, a Celery task
    is scheduled to consume the outbox row (send notifications, update
    projections, etc.).
    """

    def dispatch(self, event) -> None:
        payload = _event_payload(event)
        aggregate_id = getattr(event, "event_id", None) or getattr(
            event, "id", uuid.uuid4()
        )

        try:
            with transaction.atomic():
                outbox = EventDomainEventOutbox.objects.create(
                    event_id=event.event_id,
                    aggregate_id=aggregate_id,
                    event_type=type(event).__name__,
                    occurred_at=event.occurred_at,
                    payload=payload,
                )
        except IntegrityError:
            # Duplicate event — idempotent, safe to ignore.
            if EventDomainEventOutbox.objects.filter(event_id=event.event_id).exists():
                return
            raise

        transaction.on_commit(lambda event_id=outbox.id: _schedule(event_id))


def _event_payload(event) -> dict:
    """Serialize a domain event to a JSON-safe dict."""
    if is_dataclass(event):
        payload = asdict(event)
    elif hasattr(event, "__dict__"):
        payload = dict(vars(event))
    else:
        payload = {"event": str(event)}
    serialized = json.loads(json.dumps(payload, cls=DjangoJSONEncoder, default=str))
    return serialized


def _schedule(event_id: uuid.UUID) -> None:
    """Schedule the outbox processing task after commit."""
    try:
        from tasks.event_domain_events import (
            publish_event_domain_event_task,
        )

        publish_event_domain_event_task.delay(str(event_id))
    except Exception:  # noqa: BLE001 - deliberate boundary catch
        # The durable row remains pending; the retry worker is the recovery path.
        logger.debug(
            "event_outbox_schedule_deferred",
            extra={"outbox_id": str(event_id)},
        )
