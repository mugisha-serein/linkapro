"""Django adapter for the SecurityEvent (audit trail) repository port."""

from __future__ import annotations

import json
import uuid
from typing import Any

from django.core.serializers.json import DjangoJSONEncoder

from domain.identity.security import SecurityEvent
from infrastructure.identity.django_models import security_event_record_model


class DjangoSecurityEventRepository:
    """Append-only audit store backed by ``SecurityEventRecord`` rows."""

    def append(self, event: SecurityEvent) -> None:
        SecurityEventRecord = security_event_record_model()
        SecurityEventRecord.objects.create(
            user_id=event.user_id,
            event_type=event.event_type.value,
            severity=event.severity.value,
            occurred_at=event.occurred_at,
            ip_address=event.ip_address,
            user_agent=event.user_agent,
            device_label=event.device_label,
            details=self._serialize_details(event.details),
        )

    def list_for_user(
        self, user_id: uuid.UUID, *, limit: int = 50
    ) -> list[SecurityEvent]:
        SecurityEventRecord = security_event_record_model()
        rows = SecurityEventRecord.objects.filter(user_id=user_id).order_by(
            "-occurred_at"
        )[:limit]
        return [self._to_domain_event(row) for row in rows]

    @staticmethod
    def _serialize_details(details: Any) -> dict:
        if details is None:
            return {}
        return json.loads(json.dumps(dict(details), cls=DjangoJSONEncoder, default=str))

    @staticmethod
    def _to_domain_event(row) -> SecurityEvent:
        return SecurityEvent(
            user_id=row.user_id,
            event_type=row.event_type,
            occurred_at=row.occurred_at,
            id=row.id,
            severity=row.severity,
            ip_address=row.ip_address,
            user_agent=row.user_agent,
            device_label=row.device_label,
            details=row.details,
        )


__all__ = ["DjangoSecurityEventRepository"]
