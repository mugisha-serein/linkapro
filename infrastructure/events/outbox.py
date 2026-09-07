"""Outbox dispatcher for event-planning domain events.

Durable outbox publication: domain events are inserted into
``EventDomainEventOutbox`` inside the CURRENT transaction (the caller's
UoW).  After the outermost transaction commits, a Celery task is
scheduled via ``transaction.on_commit`` to consume the outbox row.

IMPORTANT: This dispatcher must NOT wrap its writes in a nested
``transaction.atomic()``.  The caller's UoW already provides the
atomic context.  Nested atomic blocks create inner savepoints whose
``on_commit`` callbacks fire prematurely — before the outer transaction
commits.

Idempotency: ``idempotency_key`` ensures the same domain event cannot
be inserted twice — duplicate dispatches are silently ignored.
"""

from __future__ import annotations

import json
import logging
import uuid
from dataclasses import asdict, is_dataclass

from django.core.serializers.json import DjangoJSONEncoder
from django.db import IntegrityError, transaction

from infrastructure.events.outbox_models import EventDomainEventOutbox

logger = logging.getLogger(__name__)


class EventOutboxDispatcher:
    """Durably insert event-planning domain events and schedule publication.

    Each domain event is inserted into ``EventDomainEventOutbox`` inside the
    current transaction.  After the transaction commits, a Celery task
    is scheduled to consume the outbox row.

    ``idempotency_key`` ensures the same domain event cannot be inserted
    twice — duplicate dispatches are silently ignored.
    """

    def dispatch(self, event) -> None:
        """Insert a domain event into the outbox within the current transaction.

        The caller's UoW (``EventUnitOfWorkImpl``) provides the atomic
        context.  This method writes directly into that transaction —
        no nested ``atomic()`` block.

        The ``transaction.on_commit`` callback is registered on the
        OUTERMOST transaction (the UoW), so the Celery task is only
        scheduled after the entire UoW commits successfully.
        """
        payload = _event_payload(event)

        # event_id: unique identifier for this specific domain event instance.
        event_uuid = getattr(event, "event_id", None) or getattr(event, "id", None)
        if event_uuid is None:
            event_uuid = uuid.uuid4()

        # aggregate_id: the parent aggregate the event belongs to.
        aggregate_id = getattr(event, "event_id", None) or getattr(event, "id", uuid.uuid4())

        # occurred_at must be present on all hardened domain events.
        occurred_at = getattr(event, "occurred_at", None)
        if occurred_at is None:
            from django.utils import timezone
            occurred_at = timezone.now()
            logger.warning(
                "outbox_event_missing_occurred_at",
                extra={"event_type": type(event).__name__},
            )

        # Build idempotency key from event identity.
        idempotency_key = f"{type(event).__name__}:{event_uuid}:{occurred_at}"

        # Write directly into the caller's transaction (no nested atomic).
        try:
            outbox = EventDomainEventOutbox.objects.create(
                event_id=event_uuid,
                aggregate_id=aggregate_id,
                event_type=type(event).__name__,
                occurred_at=occurred_at,
                payload=payload,
                idempotency_key=idempotency_key,
            )
        except IntegrityError:
            # Duplicate idempotency_key — safe to ignore.
            logger.debug(
                "outbox_duplicate_event_skipped",
                extra={
                    "idempotency_key": idempotency_key,
                    "event_type": type(event).__name__,
                },
            )
            return

        # Register on_commit on the CURRENT (outermost) transaction.
        # This ensures the Celery task is only scheduled after the
        # entire UoW commits — not after a nested savepoint.
        transaction.on_commit(lambda outbox_id=outbox.id: _schedule(outbox_id))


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


def _schedule(outbox_id: uuid.UUID) -> None:
    """Schedule the outbox processing task after commit."""
    try:
        from tasks.event_domain_events import (
            publish_event_domain_event_task,
        )

        publish_event_domain_event_task.delay(str(outbox_id))
    except Exception:
        logger.warning(
            "event_outbox_schedule_failed",
            extra={"outbox_id": str(outbox_id)},
            exc_info=True,
        )
