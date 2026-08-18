"""Security-event model — an append-only audit record for the identity."""

import types
import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum


class SecurityEventType(str, Enum):
    LOGIN_SUCCEEDED = "login_succeeded"
    LOGIN_FAILED = "login_failed"
    LOGIN_LOCKED = "login_locked"
    LOGOUT = "logout"
    PASSWORD_CHANGED = "password_changed"
    PASSWORD_RESET_REQUESTED = "password_reset_requested"
    PASSWORD_RESET_COMPLETED = "password_reset_completed"
    EMAIL_CHANGED = "email_changed"
    EMAIL_VERIFIED = "email_verified"
    USERNAME_CHANGED = "username_changed"
    MFA_ENABLED = "mfa_enabled"
    MFA_DISABLED = "mfa_disabled"
    # The enrolled TOTP authenticator was swapped for a new one (MFA stays
    # enabled, but every live session is invalidated by the replacement).
    MFA_REPLACED = "mfa_replaced"
    RECOVERY_CODES_GENERATED = "recovery_codes_generated"
    RECOVERY_CODE_USED = "recovery_code_used"
    SESSION_REVOKED = "session_revoked"
    ALL_SESSIONS_REVOKED = "all_sessions_revoked"
    ROLE_CHANGED = "role_changed"
    ACCOUNT_ACTIVATED = "account_activated"
    ACCOUNT_DEACTIVATED = "account_deactivated"
    ACCOUNT_SUSPENDED = "account_suspended"
    ACCOUNT_RESTORED = "account_restored"
    ACCOUNT_LOCKED = "account_locked"
    ACCOUNT_UNLOCKED = "account_unlocked"
    OAUTH_LINKED = "oauth_linked"
    OAUTH_UNLINKED = "oauth_unlinked"


class SecurityEventSeverity(str, Enum):
    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"


# Default severity per event type; callers may override per event when
# context escalates it (e.g. a login failure after N attempts becomes
# WARNING even though a single failure is INFO).
_DEFAULT_SEVERITY: dict[SecurityEventType, SecurityEventSeverity] = {
    SecurityEventType.LOGIN_SUCCEEDED: SecurityEventSeverity.INFO,
    SecurityEventType.LOGIN_FAILED: SecurityEventSeverity.WARNING,
    SecurityEventType.LOGIN_LOCKED: SecurityEventSeverity.CRITICAL,
    SecurityEventType.LOGOUT: SecurityEventSeverity.INFO,
    SecurityEventType.PASSWORD_CHANGED: SecurityEventSeverity.WARNING,
    SecurityEventType.PASSWORD_RESET_REQUESTED: SecurityEventSeverity.WARNING,
    SecurityEventType.PASSWORD_RESET_COMPLETED: SecurityEventSeverity.WARNING,
    SecurityEventType.EMAIL_CHANGED: SecurityEventSeverity.WARNING,
    SecurityEventType.EMAIL_VERIFIED: SecurityEventSeverity.INFO,
    SecurityEventType.USERNAME_CHANGED: SecurityEventSeverity.INFO,
    SecurityEventType.MFA_ENABLED: SecurityEventSeverity.WARNING,
    SecurityEventType.MFA_DISABLED: SecurityEventSeverity.CRITICAL,
    # MFA remains enabled after a replacement (unlike disable), but the swap
    # invalidates every session, so it is WARNING — same tier as enrollment.
    SecurityEventType.MFA_REPLACED: SecurityEventSeverity.WARNING,
    SecurityEventType.RECOVERY_CODES_GENERATED: SecurityEventSeverity.WARNING,
    SecurityEventType.RECOVERY_CODE_USED: SecurityEventSeverity.INFO,
    SecurityEventType.SESSION_REVOKED: SecurityEventSeverity.INFO,
    SecurityEventType.ALL_SESSIONS_REVOKED: SecurityEventSeverity.WARNING,
    SecurityEventType.ROLE_CHANGED: SecurityEventSeverity.WARNING,
    SecurityEventType.ACCOUNT_ACTIVATED: SecurityEventSeverity.INFO,
    SecurityEventType.ACCOUNT_DEACTIVATED: SecurityEventSeverity.INFO,
    SecurityEventType.ACCOUNT_SUSPENDED: SecurityEventSeverity.WARNING,
    SecurityEventType.ACCOUNT_RESTORED: SecurityEventSeverity.INFO,
    SecurityEventType.ACCOUNT_LOCKED: SecurityEventSeverity.WARNING,
    SecurityEventType.ACCOUNT_UNLOCKED: SecurityEventSeverity.INFO,
    SecurityEventType.OAUTH_LINKED: SecurityEventSeverity.INFO,
    SecurityEventType.OAUTH_UNLINKED: SecurityEventSeverity.WARNING,
}


def severity_for(event_type: SecurityEventType | str) -> SecurityEventSeverity:
    return _DEFAULT_SEVERITY[SecurityEventType(event_type)]


@dataclass(frozen=True, eq=False)
class SecurityEvent:
    """An immutable, append-only record of a security-relevant action.

    Written by application services as aggregate events fire (or by
    authentication infrastructure), never mutated after creation. ``eq=False``
    is deliberate: every record is a unique observation, and a frozen payload
    dict is unhashable, so value equality/hashing would be wrong or broken.
    ``details`` is exposed read-only through a mapping proxy so a frozen
    record cannot be mutated through its payload.
    """

    user_id: uuid.UUID
    event_type: SecurityEventType | str
    occurred_at: datetime
    id: uuid.UUID = field(default_factory=uuid.uuid4)
    severity: SecurityEventSeverity | str | None = None
    ip_address: str | None = None
    user_agent: str | None = None
    device_label: str | None = None
    details: Mapping[str, object] | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "event_type", SecurityEventType(self.event_type))
        object.__setattr__(
            self,
            "severity",
            SecurityEventSeverity(self.severity)
            if self.severity is not None
            else severity_for(self.event_type),
        )
        if self.occurred_at.tzinfo is None or self.occurred_at.utcoffset() is None:
            raise ValueError("occurred_at must be timezone-aware")
        if self.details is not None:
            object.__setattr__(
                self,
                "details",
                types.MappingProxyType(dict(self.details)),
            )
