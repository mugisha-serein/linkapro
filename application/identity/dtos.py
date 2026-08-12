"""Data Transfer Objects for identity module."""

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover - type-only import, avoids cycles
    from application.identity.authentication import AuthenticationStatus


@dataclass(frozen=True)
class AccountDTO:
    id: uuid.UUID
    email: str
    first_name: str
    last_name: str
    role: str
    is_active: bool
    is_verified: bool
    created_at: datetime
    last_login: datetime | None
    display_name: str | None = None
    avatar: str | None = None
    has_password: bool | None = None
    requires_password_setup: bool | None = None
    two_factor_enabled: bool | None = None
    auth_token_version: int = 0
    is_authenticated: bool | None = None
    onboarding_complete: bool | None = None
    # Full domain account status value (e.g. "suspended", "locked"), letting
    # callers distinguish restricted states that collapse into is_active=False.
    status: str | None = None


@dataclass(frozen=True)
class AuthenticationResult:
    # Closed set of wire statuses: every producer assigns an
    # AuthenticationStatus member and every consumer compares against one, so
    # the annotation records the contract instead of allowing arbitrary values.
    status: "AuthenticationStatus"
    user: object | None = None
    access_token: str | None = field(default=None, repr=False)
    refresh_token: str | None = field(default=None, repr=False)
    temp_token: str | None = field(default=None, repr=False)
    bootstrap_user: dict | None = None


@dataclass(frozen=True)
class SessionBootstrap:
    id: uuid.UUID
    email: str
    role: str
    first_name: str
    last_name: str
    display_name: str
    avatar: str | None
    is_active: bool
    is_verified: bool
    has_password: bool
    requires_password_setup: bool
    two_factor_enabled: bool
    auth_token_version: int = 0
    created_at: str | None = None
    last_login: str | None = None
    is_authenticated: bool = True
    onboarding_complete: bool = True
    status: str | None = None

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "email": self.email,
            "role": self.role,
            "first_name": self.first_name,
            "last_name": self.last_name,
            "display_name": self.display_name,
            "avatar": self.avatar,
            "is_active": self.is_active,
            "is_verified": self.is_verified,
            "has_password": self.has_password,
            "requires_password_setup": self.requires_password_setup,
            "two_factor_enabled": self.two_factor_enabled,
            "auth_token_version": self.auth_token_version,
            "created_at": self.created_at,
            "last_login": self.last_login,
            "is_authenticated": self.is_authenticated,
            "onboarding_complete": self.onboarding_complete,
            "status": self.status,
        }


@dataclass(frozen=True)
class TwoFactorSetupDTO:
    enrollment_id: str
    secret: str = field(repr=False)
    provisioning_uri: str


UserDTO = AccountDTO
