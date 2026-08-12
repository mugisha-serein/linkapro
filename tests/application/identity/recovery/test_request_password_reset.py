import uuid

import pytest

from application.identity.recovery import (
    NO_ACTIVE_ACCOUNT_REASON,
    RequestPasswordResetUseCase,
)
from domain.identity.credentials import InvalidEmailError


class FakeAccountRepository:
    def __init__(self, user=None):
        self.user = user
        self.looked_up = None

    def get_by_email(self, email):
        self.looked_up = email
        return self.user


class FakeUser:
    def __init__(self, *, is_active=True):
        self.id = uuid.uuid4()
        self.is_active = is_active


class FakeGateway:
    def __init__(self, queued=True):
        self.queued = queued
        self.user_id = None

    def request_password_reset(self, user_id) -> bool:
        self.user_id = user_id
        return self.queued


def test_request_password_reset_active_user_normalizes_email_and_delegates():
    user = FakeUser(is_active=True)
    account_repository = FakeAccountRepository(user=user)
    gateway = FakeGateway(queued=True)

    result = RequestPasswordResetUseCase(
        account_repository=account_repository,
        gateway=gateway,
    ).execute(email="  User@Example.COM  ")

    assert result.queued is True
    assert result.reason is None
    assert str(account_repository.looked_up) == "user@example.com"
    assert gateway.user_id == user.id


def test_request_password_reset_missing_user_returns_false_without_delivery():
    account_repository = FakeAccountRepository(user=None)
    gateway = FakeGateway()

    result = RequestPasswordResetUseCase(
        account_repository=account_repository,
        gateway=gateway,
    ).execute(email="missing@example.com")

    assert result.queued is False
    assert result.reason == NO_ACTIVE_ACCOUNT_REASON
    assert gateway.user_id is None


def test_request_password_reset_inactive_user_returns_false_without_delivery():
    user = FakeUser(is_active=False)
    account_repository = FakeAccountRepository(user=user)
    gateway = FakeGateway()

    result = RequestPasswordResetUseCase(
        account_repository=account_repository,
        gateway=gateway,
    ).execute(email="inactive@example.com")

    assert result.queued is False
    assert result.reason == NO_ACTIVE_ACCOUNT_REASON
    assert gateway.user_id is None


def test_request_password_reset_preserves_generic_false_delivery_result():
    user = FakeUser(is_active=True)
    account_repository = FakeAccountRepository(user=user)
    gateway = FakeGateway(queued=False)

    result = RequestPasswordResetUseCase(
        account_repository=account_repository,
        gateway=gateway,
    ).execute(email="active@example.com")

    assert result.queued is False
    assert result.reason is None
    assert gateway.user_id == user.id


def test_request_password_reset_invalid_email_raises():
    account_repository = FakeAccountRepository(user=None)
    gateway = FakeGateway()

    with pytest.raises(InvalidEmailError):
        RequestPasswordResetUseCase(
            account_repository=account_repository,
            gateway=gateway,
        ).execute(email="not-an-email")
