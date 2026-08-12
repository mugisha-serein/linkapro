"""OAuth-domain events."""

import uuid
from dataclasses import dataclass

from domain.identity.shared import DomainEvent, SecurityReason


def _normalize_reason(reason: SecurityReason | str | None) -> SecurityReason | None:
    if reason is None or isinstance(reason, SecurityReason):
        return reason
    return SecurityReason(reason)


@dataclass(frozen=True)
class UserOAuthLinked(DomainEvent):
    user_id: uuid.UUID
    provider: str
    actor_user_id: uuid.UUID | None = None
    reason: SecurityReason | str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "reason", _normalize_reason(self.reason))
