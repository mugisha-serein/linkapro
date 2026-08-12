from datetime import timedelta
from unittest.mock import patch

import pytest
from django.core.cache import cache
from django.utils import timezone

from application.identity.errors import UserNotFoundError
from infrastructure.identity.email_verification_nudge import mark_email_sent
from interface.identity.models import User as DjangoUser
from tasks.verification_tasks import (
    send_missed_verification_emails,
    send_missed_verification_emails_task,
)

pytestmark = pytest.mark.django_db


class _RecordingUseCase:
    def __init__(self):
        self.dispatched = []

    def execute(self, *, user_id):
        self.dispatched.append(user_id)


@pytest.fixture(autouse=True)
def _clear_cache():
    cache.clear()
    yield
    cache.clear()


def _create_user(
    email,
    *,
    days_old=10,
    status="pending_verification",
    is_active=True,
    is_verified=False,
):
    user = DjangoUser.objects.create_user(
        email=email,
        password="StrongPass1!",
        first_name="Nudge",
        last_name="User",
        role="planner",
        is_active=is_active,
        is_verified=is_verified,
        status=status,
    )
    DjangoUser.objects.filter(id=user.id).update(
        created_at=timezone.now() - timedelta(days=days_old)
    )
    return user


def _run(grace_minutes=1, **kwargs):
    use_case = _RecordingUseCase()
    with patch(
        "tasks.verification_tasks.get_request_email_verification_use_case",
        return_value=use_case,
    ):
        result = send_missed_verification_emails(grace_minutes=grace_minutes, **kwargs)
    return result, use_case


def test_sends_only_to_old_unverified_accounts():
    old = _create_user("old@example.com")
    _create_user("verified@example.com", status="active", is_verified=True)
    _create_user("recent@example.com", days_old=0)
    _create_user(
        "deactivated@example.com",
        status="deactivated_pending_verification",
        is_active=False,
    )
    _create_user(
        "suspended@example.com",
        status="suspended_pending_verification",
        is_active=False,
    )
    _create_user(
        "locked@example.com",
        status="locked_pending_verification",
        is_active=False,
    )

    result, use_case = _run()

    assert result == {
        "attempted": 1,
        "sent": 1,
        "failed": 0,
        "skipped_cooldown": 0,
        "skipped_missing": 0,
    }
    assert use_case.dispatched == [old.id]


def test_grace_period_skips_recently_registered_accounts():
    _create_user("fresh@example.com", days_old=0)

    result, use_case = _run(grace_minutes=30)

    assert result["attempted"] == 0
    assert result["sent"] == 0
    assert use_case.dispatched == []


def test_cooldown_marker_prevents_resending():
    user = _create_user("cooldown@example.com")

    first, use_case = _run()
    # The sender marks the address after a successful dispatch; simulate that
    # side effect so the second run sees the cooldown.
    mark_email_sent(user.email)
    second, _ = _run()

    assert first["sent"] == 1
    assert second["sent"] == 0
    assert second["skipped_cooldown"] == 1
    assert len(use_case.dispatched) == 1


def test_failure_is_isolated_per_user():
    failing_user = _create_user("failing@example.com")
    healthy_user = _create_user("healthy@example.com")
    dispatched = []

    class UseCase:
        def execute(self, *, user_id):
            if user_id == failing_user.id:
                raise RuntimeError("sender down")
            dispatched.append(user_id)

    with patch(
        "tasks.verification_tasks.get_request_email_verification_use_case",
        return_value=UseCase(),
    ):
        result = send_missed_verification_emails(grace_minutes=1)

    assert result["failed"] == 1
    assert result["sent"] == 1
    assert dispatched == [healthy_user.id]


def test_user_not_found_race_is_skipped():
    user = _create_user("race@example.com")

    class UseCase:
        def execute(self, *, user_id):
            raise UserNotFoundError("User not found")

    with patch(
        "tasks.verification_tasks.get_request_email_verification_use_case",
        return_value=UseCase(),
    ):
        result = send_missed_verification_emails(grace_minutes=1)

    assert result["skipped_missing"] == 1
    assert result["failed"] == 0
    assert result["sent"] == 0
    assert result["attempted"] == 1
    assert user.id


def test_batch_size_limits_attempts():
    _create_user("one@example.com")
    _create_user("two@example.com")

    result, _use_case = _run(batch_size=1)

    assert result["attempted"] == 1
    assert result["sent"] == 1


def test_legacy_blank_status_unverified_account_is_targeted():
    user = DjangoUser.objects.create_user(
        email="legacy@example.com",
        password="StrongPass1!",
        first_name="Legacy",
        last_name="User",
        role="planner",
        is_active=True,
        is_verified=False,
        status="",
    )
    DjangoUser.objects.filter(id=user.id).update(
        created_at=timezone.now() - timedelta(days=5)
    )

    result, use_case = _run()

    assert result["sent"] == 1
    assert use_case.dispatched == [user.id]


def test_task_wrapper_delegates():
    expected = {
        "attempted": 0,
        "sent": 0,
        "failed": 0,
        "skipped_cooldown": 0,
        "skipped_missing": 0,
    }
    with patch(
        "tasks.verification_tasks.send_missed_verification_emails",
        return_value=expected,
    ) as core:
        result = send_missed_verification_emails_task.apply(args=[50]).get()

    core.assert_called_once_with(batch_size=50)
    assert result == expected
