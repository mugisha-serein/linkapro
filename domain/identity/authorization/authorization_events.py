"""Authorization-domain events."""

import uuid
from dataclasses import dataclass

from domain.identity.account.account_role import UserRole
from domain.identity.shared import DomainEvent, SecurityReason


def _normalize_reason(reason: SecurityReason | str | None) -> SecurityReason | None:
    if reason is None or isinstance(reason, SecurityReason):
        return reason
    return SecurityReason(reason)


@dataclass(frozen=True)
class UserRoleChanged(DomainEvent):
    user_id: uuid.UUID
    previous_role: UserRole
    new_role: UserRole
    actor_user_id: uuid.UUID | None = None
    reason: SecurityReason | str | None = None
    auth_token_version: int | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "previous_role", UserRole(self.previous_role))
        object.__setattr__(self, "new_role", UserRole(self.new_role))
        object.__setattr__(self, "reason", _normalize_reason(self.reason))
