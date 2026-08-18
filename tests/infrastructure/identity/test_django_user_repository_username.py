"""Username persistence round-trip through the DjangoUserRepository."""

import uuid

import pytest

from domain.identity.account import User as DomainUser
from domain.identity.account import UserRole
from domain.identity.credentials import Email, PasswordHash, PlainPassword
from domain.identity.identity import Username
from infrastructure.identity.django_user_repository import DjangoUserRepository
from interface.identity.models import User as DjangoUser

pytestmark = pytest.mark.django_db


def _repo():
    # Use a trivial no-op key provider so tests run without Vault.
    return DjangoUserRepository(key_provider=None)


class _NoopKeyProvider:
    def wrap_dek(self, dek):
        return b"wrapped:" + dek

    def unwrap_dek(self, wrapped):
        return wrapped[len(b"wrapped:") :]


def _domain_user(email="username-test@example.com", username=None):
    return DomainUser(
        id=uuid.uuid4(),
        email=Email(email),
        password_hash=PasswordHash("hashed"),
        first_name="Username",
        last_name="Test",
        role=UserRole.PLANNER,
        is_active=True,
        is_verified=True,
        username=username,
    )


def test_save_and_load_preserves_username():
    user = _domain_user(username=Username("alice"))
    repo = _repo()
    repo.save(user)

    loaded = repo.get_by_id(user.id)
    assert loaded is not None
    assert loaded.username is not None
    assert loaded.username.value == "alice"


def test_save_and_load_without_username():
    user = _domain_user()
    repo = _repo()
    repo.save(user)

    loaded = repo.get_by_id(user.id)
    assert loaded is not None
    assert loaded.username is None


def test_set_username_via_domain_mutator_persists():
    user = _domain_user()
    repo = _repo()
    repo.save(user)

    user.set_username(Username("bob"))
    repo.save(user)

    loaded = repo.get_by_id(user.id)
    assert loaded.username is not None
    assert loaded.username.value == "bob"


def test_clear_username_persists():
    user = _domain_user(username=Username("carol"))
    repo = _repo()
    repo.save(user)

    user.set_username(None)
    repo.save(user)

    loaded = repo.get_by_id(user.id)
    assert loaded.username is None


def test_replace_username_persists():
    user = _domain_user(username=Username("dave"))
    repo = _repo()
    repo.save(user)

    user.set_username(Username("eve"))
    repo.save(user)

    loaded = repo.get_by_id(user.id)
    assert loaded.username is not None
    assert loaded.username.value == "eve"


def test_username_round_trip_preserves_uppercase_normalisation():
    """Username is normalised to lowercase by the value object."""
    user = _domain_user(username=Username("Frank"))
    repo = _repo()
    repo.save(user)

    loaded = repo.get_by_id(user.id)
    assert loaded.username is not None
    assert loaded.username.value == "frank"


def test_register_new_user_with_username_persists():
    user = DomainUser.register_new(
        id=uuid.uuid4(),
        email=Email("reg-username@example.com"),
        password_hash=PasswordHash("hashed"),
        first_name="Reg",
        last_name="User",
        role=UserRole.PLANNER,
        is_verified=True,
    )
    user.set_username(Username("reg-user"))
    repo = _repo()
    repo.save(user)

    loaded = repo.get_by_id(user.id)
    assert loaded is not None
    assert loaded.username is not None
    assert loaded.username.value == "reg-user"
