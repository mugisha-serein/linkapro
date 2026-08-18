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


@dataclass(frozen=True)
class UserEmailChanged(DomainEvent):
    """The account's mutable email identifier was replaced.

    The email is not the identity key (``User.id`` is); a change drops the
    verified dimension — the new address must be re-verified — and rotates
    ``auth_token_version`` so every live session is invalidated immediately.
    """

    user_id: uuid.UUID
    previous_email: Email
    new_email: Email
    reason: SecurityReason | str | None = None
    # Set when the change also issued a verification challenge for the new
    # address (user-initiated email change); ``None`` for reconciliations
    # driven by a trusted provider identity (e.g. Google email sync), where
    # the address is already verified.
    verification_challenge_id: uuid.UUID | None = None
    auth_token_version: int | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "reason", _normalize_reason(self.reason))


@dataclass(frozen=True)
class UserUsernameChanged(DomainEvent):
    """The optional username identifier was set, replaced, or cleared.

    Unlike an email change, this does NOT rotate ``auth_token_version``:
    username is not an authentication factor in this system (login is keyed
    by email), so no live session is affected. Uniqueness is enforced at the
    persistence layer, not here.
    """

    user_id: uuid.UUID
    previous_username: str | None
    new_username: str | None
    reason: SecurityReason | str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "reason", _normalize_reason(self.reason))
