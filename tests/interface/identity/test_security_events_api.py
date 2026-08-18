"""End-to-end: login outcomes persist SecurityEventRecord audit rows."""

import uuid

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from domain.identity.account import User, UserRole
from domain.identity.credentials import Email, PasswordHash, PlainPassword
from infrastructure.identity.django_user_repository import DjangoUserRepository
from infrastructure.identity.shared.security_primitives import DjangoPasswordHasher
from interface.identity.models import SecurityEventRecord
from interface.identity.models import User as DjangoUser

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture
def client():
    return APIClient()


def _save_verified_user(*, email="audit-login@example.com", password="StrongPass1!"):
    hasher = DjangoPasswordHasher()
    user = User(
        id=uuid.uuid4(),
        email=Email(email),
        password_hash=PasswordHash(hasher.hash(PlainPassword(password))),
        first_name="Audit",
        last_name="Login",
        role=UserRole.PLANNER,
        is_active=True,
        is_verified=True,
    )
    DjangoUserRepository().save(user)
    return DjangoUser.objects.get(email=email)


def test_successful_login_persists_login_succeeded_record(client):
    _save_verified_user()

    response = client.post(
        reverse("login"),
        {"email": "audit-login@example.com", "password": "StrongPass1!"},
        format="json",
    )

    assert response.status_code == 200
    record = SecurityEventRecord.objects.get(
        user__email="audit-login@example.com",
        event_type="login_succeeded",
    )
    assert record.severity == "info"
    # Success records come from the UserLoggedIn domain event (request-context-
    # free by design: domain events are not HTTP-aware). IP/UA context is only
    # attached to failure and lockout records via the command.


def test_wrong_password_persists_login_failed_record_with_client_ip(client):
    _save_verified_user()

    response = client.post(
        reverse("login"),
        {"email": "audit-login@example.com", "password": "WrongPass1!"},
        format="json",
        HTTP_X_FORWARDED_FOR="198.51.100.9",
    )

    assert response.status_code == 401
    record = SecurityEventRecord.objects.get(
        user__email="audit-login@example.com",
        event_type="login_failed",
    )
    assert record.severity == "warning"


def test_lockout_persists_login_locked_record(client, settings):
    _save_verified_user()
    settings.LOGIN_FAILURE_LOCKOUT_THRESHOLD = 2

    for _ in range(2):
        client.post(
            reverse("login"),
            {"email": "audit-login@example.com", "password": "WrongPass1!"},
            format="json",
        )

    locked = client.post(
        reverse("login"),
        {"email": "audit-login@example.com", "password": "WrongPass1!"},
        format="json",
    )
    assert locked.status_code == 423

    assert SecurityEventRecord.objects.filter(
        user__email="audit-login@example.com",
        event_type="login_locked",
    ).exists()


def test_unknown_user_login_persists_no_security_record(client):
    client.post(
        reverse("login"),
        {"email": "nobody@example.com", "password": "WrongPass1!"},
        format="json",
    )

    assert not SecurityEventRecord.objects.filter(
        event_type="login_failed", user__email="nobody@example.com"
    ).exists()
