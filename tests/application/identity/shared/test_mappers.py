import uuid
from datetime import UTC, datetime

from application.identity.shared.mappers import (
    session_bootstrap_payload,
    session_bootstrap_payload_from_values,
    to_account_dto,
    to_session_bootstrap,
    to_user_dto,
)
from domain.identity.account import AccountStatus, User, UserRole
from domain.identity.credentials import Email, PasswordHash


def _user(*, auth_token_version: int = 4) -> User:
    return User(
        id=uuid.uuid4(),
        email=Email("mapper@example.com"),
        password_hash=PasswordHash("hash"),
        first_name="Map",
        last_name="Per",
        role=UserRole.ADMIN,
        status=AccountStatus.ACTIVE,
        is_active=True,
        is_verified=True,
        auth_token_version=auth_token_version,
        created_at=datetime(2026, 1, 1, tzinfo=UTC),
        last_login=datetime(2026, 1, 2, tzinfo=UTC),
    )


def test_to_user_dto_is_the_account_dto_alias():
    assert to_user_dto is to_account_dto


def test_to_account_dto_carries_auth_token_version_directly():
    user = _user(auth_token_version=7)
    dto = to_account_dto(user)

    assert dto.id == user.id
    assert dto.email == "mapper@example.com"
    assert dto.role == "admin"
    assert dto.auth_token_version == 7
    assert dto.is_authenticated is True
    assert dto.status == AccountStatus.ACTIVE.value
    assert dto.created_at == user.created_at
    assert dto.avatar is None


def test_to_session_bootstrap_and_from_values_produce_identical_wire_shape():
    user = _user(auth_token_version=3)
    bootstrap = to_session_bootstrap(user)
    assert bootstrap.auth_token_version == 3  # consistent direct access, no getattr

    from_values = session_bootstrap_payload_from_values(
        id=user.id,
        email=str(user.email),
        role=user.role.value,
        first_name=user.first_name,
        last_name=user.last_name,
        is_active=user.is_active,
        is_verified=user.is_verified,
        has_password=bool(user.password_hash),
        two_factor_enabled=user.two_factor_enabled,
        auth_token_version=user.auth_token_version,
        created_at=user.created_at,
        last_login=user.last_login,
        status=user.status.value,
    )

    # The wire shape is the same whether it came from a domain User or raw
    # persistence values — this pins the shared field table.
    assert session_bootstrap_payload(user) == from_values


def test_session_bootstrap_payload_from_values_wire_fields():
    user = _user(auth_token_version=2)
    values = session_bootstrap_payload_from_values(
        id=user.id,
        email=str(user.email),
        role=user.role.value,
        first_name=user.first_name,
        last_name=user.last_name,
        is_active=user.is_active,
        is_verified=user.is_verified,
        has_password=bool(user.password_hash),
        two_factor_enabled=user.two_factor_enabled,
        auth_token_version=user.auth_token_version,
        created_at=user.created_at,
        last_login=user.last_login,
        session_id="session-1",
        status=user.status.value,
    )

    assert values["id"] == str(user.id)
    assert values["is_authenticated"] is True
    assert values["avatar"] is None
    assert values["created_at"] == "2026-01-01T00:00:00+00:00"
    assert values["last_login"] == "2026-01-02T00:00:00+00:00"
    assert values["auth_token_version"] == 2
    assert values["session_id"] == "session-1"
    assert values["status"] == AccountStatus.ACTIVE.value


def test_session_bootstrap_payload_adds_session_id():
    user = _user()
    values = session_bootstrap_payload(user, session_id="abc-123")
    assert values["session_id"] == "abc-123"
    assert "session_id" not in session_bootstrap_payload(user)
