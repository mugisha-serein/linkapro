"""Repository round-trip tests for the Django SecurityEvent audit store."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from django.utils import timezone

from domain.identity.security import (
    SecurityEvent,
    SecurityEventSeverity,
    SecurityEventType,
)
from infrastructure.identity.django_security_event_repository import (
    DjangoSecurityEventRepository,
)
from interface.identity.models import User

pytestmark = pytest.mark.django_db


def _user() -> User:
    return User.objects.create(
        id=uuid.uuid4(),
        email=f"audit-{uuid.uuid4().hex[:6]}@example.com",
        first_name="Audit",
        last_name="Trail",
        role="planner",
        is_active=True,
        is_verified=True,
        status="active",
    )


def test_append_and_list_round_trip_preserves_fields():
    user = _user()
    occurred_at = datetime(2025, 6, 1, 12, 0, 0, tzinfo=UTC)
    repository = DjangoSecurityEventRepository()

    repository.append(
        SecurityEvent(
            user_id=user.id,
            event_type=SecurityEventType.PASSWORD_CHANGED,
            occurred_at=occurred_at,
            ip_address="203.0.113.10",
            user_agent="Mozilla/5.0 test-agent",
            device_label="My Laptop",
            details={"previous_email": "old@example.com"},
        )
    )

    events = repository.list_for_user(user.id)
    assert len(events) == 1
    event = events[0]
    assert event.user_id == user.id
    assert event.event_type is SecurityEventType.PASSWORD_CHANGED
    assert event.severity is SecurityEventSeverity.WARNING
    assert event.occurred_at == occurred_at
    assert event.ip_address == "203.0.113.10"
    assert event.user_agent == "Mozilla/5.0 test-agent"
    assert event.device_label == "My Laptop"
    assert dict(event.details) == {"previous_email": "old@example.com"}
    assert event.id is not None


def test_events_are_ordered_most_recent_first():
    user = _user()
    repository = DjangoSecurityEventRepository()
    base = datetime(2025, 6, 1, 12, 0, 0, tzinfo=UTC)
    for index, event_type in enumerate(
        [SecurityEventType.LOGIN_SUCCEEDED, SecurityEventType.LOGOUT]
    ):
        repository.append(
            SecurityEvent(
                user_id=user.id,
                event_type=event_type,
                occurred_at=base + timedelta(minutes=index),
            )
        )

    events = repository.list_for_user(user.id)
    assert [event.event_type for event in events] == [
        SecurityEventType.LOGOUT,
        SecurityEventType.LOGIN_SUCCEEDED,
    ]


def test_list_applies_limit():
    user = _user()
    repository = DjangoSecurityEventRepository()
    base = datetime(2025, 6, 1, 12, 0, 0, tzinfo=UTC)
    for index in range(5):
        repository.append(
            SecurityEvent(
                user_id=user.id,
                event_type=SecurityEventType.LOGIN_SUCCEEDED,
                occurred_at=base + timedelta(minutes=index),
            )
        )

    events = repository.list_for_user(user.id, limit=2)
    assert len(events) == 2


def test_list_is_scoped_to_the_user():
    first_user = _user()
    second_user = _user()
    repository = DjangoSecurityEventRepository()
    repository.append(
        SecurityEvent(
            user_id=first_user.id,
            event_type=SecurityEventType.LOGIN_SUCCEEDED,
            occurred_at=timezone.now(),
        )
    )
    repository.append(
        SecurityEvent(
            user_id=second_user.id,
            event_type=SecurityEventType.LOGIN_FAILED,
            occurred_at=timezone.now(),
        )
    )

    assert len(repository.list_for_user(first_user.id)) == 1
    assert (
        repository.list_for_user(first_user.id)[0].event_type
        is SecurityEventType.LOGIN_SUCCEEDED
    )
    assert len(repository.list_for_user(second_user.id)) == 1


def test_default_severity_is_applied_when_not_stored_override():
    user = _user()
    repository = DjangoSecurityEventRepository()
    repository.append(
        SecurityEvent(
            user_id=user.id,
            event_type=SecurityEventType.MFA_DISABLED,
            occurred_at=timezone.now(),
        )
    )

    event = repository.list_for_user(user.id)[0]
    assert event.severity is SecurityEventSeverity.CRITICAL


def test_nested_details_survive_serialization():
    user = _user()
    repository = DjangoSecurityEventRepository()
    repository.append(
        SecurityEvent(
            user_id=user.id,
            event_type=SecurityEventType.EMAIL_CHANGED,
            occurred_at=timezone.now(),
            details={
                "previous_email": "old@example.com",
                "new_email": "new@example.com",
                "verification": {"challenge_id": str(uuid.uuid4())},
            },
        )
    )

    event = repository.list_for_user(user.id)[0]
    assert dict(event.details) == {
        "previous_email": "old@example.com",
        "new_email": "new@example.com",
        "verification": {
            "challenge_id": next(iter(event.details["verification"].values()))
        },
    }
    assert isinstance(event.details["verification"], dict)


def test_append_creates_a_durable_row_in_the_table():
    user = _user()
    repository = DjangoSecurityEventRepository()
    repository.append(
        SecurityEvent(
            user_id=user.id,
            event_type=SecurityEventType.EMAIL_VERIFIED,
            occurred_at=timezone.now(),
        )
    )

    from interface.identity.models import SecurityEventRecord

    assert SecurityEventRecord.objects.filter(user=user).count() == 1
    row = SecurityEventRecord.objects.get(user=user)
    assert row.event_type == SecurityEventType.EMAIL_VERIFIED.value
    assert row.severity == SecurityEventSeverity.INFO.value
