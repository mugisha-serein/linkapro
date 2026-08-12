"""Account-domain events."""

import uuid
from dataclasses import dataclass

from domain.identity.credentials import Email
from domain.identity.shared import DomainEvent, SecurityReason

from .account_role import UserRole


def _normalize_reason(reason: SecurityReason | str | None) -> SecurityReason | None:
    if reason is None or isinstance(reason, SecurityReason):
        return reason
    return SecurityReason(reason)


@dataclass(frozen=True)
class UserRegistered(DomainEvent):
    user_id: uuid.UUID
    email: Email
    role: UserRole
    actor_user_id: uuid.UUID | None = None
    reason: SecurityReason | str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "reason", _normalize_reason(self.reason))


@dataclass(frozen=True)
class UserActivated(DomainEvent):
    user_id: uuid.UUID
    actor_user_id: uuid.UUID | None = None
    reason: SecurityReason | str | None = None
    auth_token_version: int | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "reason", _normalize_reason(self.reason))


@dataclass(frozen=True)
class UserDeactivated(DomainEvent):
    user_id: uuid.UUID
    actor_user_id: uuid.UUID | None = None
    reason: SecurityReason | str | None = None
    auth_token_version: int | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "reason", _normalize_reason(self.reason))


@dataclass(frozen=True)
class UserSuspended(DomainEvent):
    user_id: uuid.UUID
    reason: SecurityReason | str
    actor_user_id: uuid.UUID | None = None
    auth_token_version: int | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "reason", _normalize_reason(self.reason))


@dataclass(frozen=True)
class UserRestored(DomainEvent):
    user_id: uuid.UUID
    actor_user_id: uuid.UUID | None = None
    reason: SecurityReason | str | None = None
    auth_token_version: int | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "reason", _normalize_reason(self.reason))


@dataclass(frozen=True)
class UserLocked(DomainEvent):
    user_id: uuid.UUID
    actor_user_id: uuid.UUID | None = None
    reason: SecurityReason | str | None = None
    auth_token_version: int | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "reason", _normalize_reason(self.reason))


@dataclass(frozen=True)
class UserUnlocked(DomainEvent):
    user_id: uuid.UUID
    actor_user_id: uuid.UUID | None = None
    reason: SecurityReason | str | None = None
    auth_token_version: int | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "reason", _normalize_reason(self.reason))
