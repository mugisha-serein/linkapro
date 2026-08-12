from __future__ import annotations

from application.identity.dtos import AccountDTO, SessionBootstrap
from domain.identity.account import User


def _display_name(*, first_name: str, last_name: str, email: str) -> str:
    return f"{first_name} {last_name}".strip() or first_name or last_name or email


def account_derived_fields(
    *,
    first_name: str,
    last_name: str,
    email: str,
    is_verified: bool,
    has_password: bool,
) -> dict:
    return {
        "display_name": _display_name(
            first_name=first_name, last_name=last_name, email=email
        ),
        "requires_password_setup": not has_password,
        "onboarding_complete": bool(is_verified and has_password),
    }


def _account_field_table(
    *,
    id,
    email: str,
    role: str,
    first_name: str,
    last_name: str,
    is_active: bool,
    is_verified: bool,
    has_password: bool,
    two_factor_enabled: bool,
    auth_token_version: int,
    created_at,
    last_login,
    status: str | None,
) -> dict:
    """Single source of truth for the account field mapping.

    Every account-shaped DTO/payload is built from this table so field names
    and derived values can never drift between mappers. Callers supply the
    same raw values regardless of whether they come from a domain ``User`` or
    from persistence (see ``session_bootstrap_payload_from_values``).
    """
    derived = account_derived_fields(
        first_name=first_name,
        last_name=last_name,
        email=email,
        is_verified=is_verified,
        has_password=has_password,
    )
    return {
        "id": id,
        "email": email,
        "role": role,
        "first_name": first_name,
        "last_name": last_name,
        "display_name": derived["display_name"],
        "avatar": None,
        "is_active": is_active,
        "is_verified": is_verified,
        "has_password": has_password,
        "requires_password_setup": derived["requires_password_setup"],
        "two_factor_enabled": two_factor_enabled,
        # Consistent direct access — the aggregate always carries the version
        # (default 0), so no getattr fallback is needed.
        "auth_token_version": auth_token_version,
        "created_at": created_at,
        "last_login": last_login,
        "onboarding_complete": derived["onboarding_complete"],
        "status": status,
    }


def _account_field_table_from_user(user: User) -> dict:
    return _account_field_table(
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


def _session_bootstrap_from_table(table: dict) -> SessionBootstrap:
    """Build the wire ``SessionBootstrap`` from a ``_account_field_table`` dict."""
    return SessionBootstrap(
        id=table["id"],
        email=table["email"],
        role=table["role"],
        first_name=table["first_name"],
        last_name=table["last_name"],
        display_name=table["display_name"],
        avatar=table["avatar"],
        is_active=table["is_active"],
        is_verified=table["is_verified"],
        has_password=table["has_password"],
        requires_password_setup=table["requires_password_setup"],
        two_factor_enabled=table["two_factor_enabled"],
        auth_token_version=table["auth_token_version"],
        created_at=table["created_at"].isoformat() if table["created_at"] else None,
        last_login=table["last_login"].isoformat() if table["last_login"] else None,
        is_authenticated=True,
        onboarding_complete=table["onboarding_complete"],
        status=table["status"],
    )


def to_account_dto(user: User) -> AccountDTO:
    table = _account_field_table_from_user(user)
    return AccountDTO(**table, is_authenticated=True)


def to_session_bootstrap(user: User) -> SessionBootstrap:
    return _session_bootstrap_from_table(_account_field_table_from_user(user))


def session_bootstrap_payload(user: User, *, session_id: str | None = None) -> dict:
    values = to_session_bootstrap(user).to_dict()
    if session_id:
        values["session_id"] = str(session_id)
    return values


def session_bootstrap_payload_from_values(
    *,
    id,
    email: str,
    role: str,
    first_name: str,
    last_name: str,
    is_active: bool,
    is_verified: bool,
    has_password: bool,
    two_factor_enabled: bool,
    auth_token_version: int,
    created_at=None,
    last_login=None,
    session_id: str | None = None,
    status: str | None = None,
) -> dict:
    table = _account_field_table(
        id=id,
        email=email,
        role=role,
        first_name=first_name,
        last_name=last_name,
        is_active=is_active,
        is_verified=is_verified,
        has_password=has_password,
        two_factor_enabled=two_factor_enabled,
        auth_token_version=auth_token_version,
        created_at=created_at,
        last_login=last_login,
        status=status,
    )
    values = _session_bootstrap_from_table(table).to_dict()
    if session_id:
        values["session_id"] = str(session_id)
    return values


to_user_dto = to_account_dto
