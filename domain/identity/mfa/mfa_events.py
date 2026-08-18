"""MFA-domain events."""

import uuid
from dataclasses import dataclass

from domain.identity.shared import DomainEvent, SecurityReason


def _normalize_reason(reason: SecurityReason | str | None) -> SecurityReason | None:
    if reason is None or isinstance(reason, SecurityReason):
        return reason
    return SecurityReason(reason)


@dataclass(frozen=True)
class UserTwoFactorEnabled(DomainEvent):
    user_id: uuid.UUID
    actor_user_id: uuid.UUID | None = None
    reason: SecurityReason | str | None = None
    auth_token_version: int | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "reason", _normalize_reason(self.reason))


@dataclass(frozen=True)
class UserTwoFactorDisabled(DomainEvent):
    user_id: uuid.UUID
    actor_user_id: uuid.UUID | None = None
    reason: SecurityReason | str | None = None
    auth_token_version: int | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "reason", _normalize_reason(self.reason))


@dataclass(frozen=True)
class UserTwoFactorReplaced(DomainEvent):
    """The enrolled TOTP authenticator was swapped for a new one.

    Unlike initial enablement, the account already has two-factor enabled and
    keeps it: only the authenticator secret changes. This is a high-risk
    identity change, so it rotates ``auth_token_version`` (every live session
    must re-authenticate) and surfaces as its own event so the account owner
    can be notified.
    """

    user_id: uuid.UUID
    actor_user_id: uuid.UUID | None = None
    reason: SecurityReason | str | None = None
    auth_token_version: int | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "reason", _normalize_reason(self.reason))
