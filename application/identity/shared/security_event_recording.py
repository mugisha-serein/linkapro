"""Security-event recording at the application dispatch boundary.

Every identity use case already dispatches its domain events through the
``EventOutbox`` port. This module wraps that outbox so security-relevant
domain events additionally produce an immutable ``SecurityEvent`` audit
record, without touching any use case.

Recording order matters: the domain event is forwarded to the durable outbox
FIRST, and only a successfully forwarded event is recorded. Both writes share
the caller's unit of work, so a failed audit insert rolls the whole use case
back (fail-closed audit integrity).
"""

import uuid
from collections.abc import Callable

from domain.identity.account import (
    UserActivated,
    UserDeactivated,
    UserEmailChanged,
    UserLocked,
    UserRestored,
    UserSuspended,
    UserUnlocked,
    UserUsernameChanged,
)
from domain.identity.authentication import UserLoggedIn
from domain.identity.authorization import UserRoleChanged
from domain.identity.credentials import UserPasswordChanged
from domain.identity.mfa import (
    UserTwoFactorDisabled,
    UserTwoFactorEnabled,
    UserTwoFactorReplaced,
)
from domain.identity.oauth import UserOAuthLinked
from domain.identity.recovery import PasswordResetRequested
from domain.identity.security import (
    SecurityEvent,
    SecurityEventSeverity,
    SecurityEventType,
)
from domain.identity.sessions import (
    RefreshTokenReplayDetected,
    TokenFamilyRevoked,
)
from domain.identity.verification import UserVerified

from .ports import EventOutbox, SecurityEventRepository

_SecurityEventBuilder = Callable[[object], SecurityEvent | None]


def _basic(
    event_type: SecurityEventType,
    *,
    severity: SecurityEventSeverity | None = None,
) -> _SecurityEventBuilder:
    def build(event) -> SecurityEvent | None:
        user_id = getattr(event, "user_id", None)
        if user_id is None:
            return None
        return SecurityEvent(
            user_id=uuid.UUID(str(user_id)),
            event_type=event_type,
            occurred_at=event.occurred_at,
            severity=severity,
        )

    return build


def _email_changed(event) -> SecurityEvent | None:
    return SecurityEvent(
        user_id=event.user_id,
        event_type=SecurityEventType.EMAIL_CHANGED,
        occurred_at=event.occurred_at,
        details={
            "previous_email": str(event.previous_email),
            "new_email": str(event.new_email),
        },
    )


def _role_changed(event) -> SecurityEvent | None:
    return SecurityEvent(
        user_id=event.user_id,
        event_type=SecurityEventType.ROLE_CHANGED,
        occurred_at=event.occurred_at,
        details={
            "previous_role": event.previous_role.value,
            "new_role": event.new_role.value,
        },
    )


def _suspended(event) -> SecurityEvent | None:
    details = {"reason": str(event.reason)} if event.reason else {}
    return SecurityEvent(
        user_id=event.user_id,
        event_type=SecurityEventType.ACCOUNT_SUSPENDED,
        occurred_at=event.occurred_at,
        details=details,
    )


def _oauth_linked(event) -> SecurityEvent | None:
    return SecurityEvent(
        user_id=event.user_id,
        event_type=SecurityEventType.OAUTH_LINKED,
        occurred_at=event.occurred_at,
        details={"provider": event.provider},
    )


def _username_changed(event) -> SecurityEvent | None:
    return SecurityEvent(
        user_id=event.user_id,
        event_type=SecurityEventType.USERNAME_CHANGED,
        occurred_at=event.occurred_at,
        details={
            "previous_username": event.previous_username,
            "new_username": event.new_username,
        },
    )


def _family_revoked(event) -> SecurityEvent | None:
    # TokenFamilyRevoked may carry no resolvable user; nothing to attribute
    # the audit record to in that case.
    if event.user_id is None:
        return None
    return SecurityEvent(
        user_id=uuid.UUID(str(event.user_id)),
        event_type=SecurityEventType.ALL_SESSIONS_REVOKED,
        occurred_at=event.occurred_at,
        details={"reason": event.reason} if event.reason else None,
    )


def _replay_detected(event) -> SecurityEvent | None:
    if event.user_id is None:
        return None
    # Refresh-token replay is an active-theft signal: WARNING, not the INFO
    # default of SESSION_REVOKED.
    return SecurityEvent(
        user_id=uuid.UUID(str(event.user_id)),
        event_type=SecurityEventType.SESSION_REVOKED,
        occurred_at=event.occurred_at,
        severity=SecurityEventSeverity.WARNING,
        details={"reason": "refresh_token_replay"},
    )


# Domain event class name -> SecurityEvent builder. Keyed by name so the
# mapping survives re-imports of the event classes and stays trivially
# extensible. Deliberately excludes: UserRegistered (account creation is
# logged elsewhere), RefreshTokenRotated (normal rotation is not an audit
# event), and the verification challenge lifecycle (noisy, not security
# relevant).
_BUILDERS: dict[str, _SecurityEventBuilder] = {
    UserLoggedIn.__name__: _basic(SecurityEventType.LOGIN_SUCCEEDED),
    UserPasswordChanged.__name__: _basic(SecurityEventType.PASSWORD_CHANGED),
    PasswordResetRequested.__name__: _basic(SecurityEventType.PASSWORD_RESET_REQUESTED),
    UserEmailChanged.__name__: _email_changed,
    UserVerified.__name__: _basic(SecurityEventType.EMAIL_VERIFIED),
    UserUsernameChanged.__name__: _username_changed,
    UserTwoFactorEnabled.__name__: _basic(SecurityEventType.MFA_ENABLED),
    UserTwoFactorDisabled.__name__: _basic(SecurityEventType.MFA_DISABLED),
    UserTwoFactorReplaced.__name__: _basic(SecurityEventType.MFA_REPLACED),
    UserRoleChanged.__name__: _role_changed,
    UserActivated.__name__: _basic(SecurityEventType.ACCOUNT_ACTIVATED),
    UserDeactivated.__name__: _basic(SecurityEventType.ACCOUNT_DEACTIVATED),
    UserSuspended.__name__: _suspended,
    UserRestored.__name__: _basic(SecurityEventType.ACCOUNT_RESTORED),
    UserLocked.__name__: _basic(SecurityEventType.ACCOUNT_LOCKED),
    UserUnlocked.__name__: _basic(SecurityEventType.ACCOUNT_UNLOCKED),
    UserOAuthLinked.__name__: _oauth_linked,
    TokenFamilyRevoked.__name__: _family_revoked,
    RefreshTokenReplayDetected.__name__: _replay_detected,
}


def security_event_for(event) -> SecurityEvent | None:
    """Translate a dispatched domain event into an audit record, if any."""
    builder = _BUILDERS.get(type(event).__name__)
    if builder is None:
        return None
    return builder(event)


class SecurityEventRecordingDispatcher:
    """EventOutbox decorator that also appends SecurityEvent audit records."""

    def __init__(
        self,
        outbox: EventOutbox,
        security_event_repository: SecurityEventRepository,
    ) -> None:
        self.outbox = outbox
        self.security_event_repository = security_event_repository

    def dispatch(self, event) -> None:
        self.outbox.dispatch(event)
        security_event = security_event_for(event)
        if security_event is not None:
            self.security_event_repository.append(security_event)


__all__ = ["SecurityEventRecordingDispatcher", "security_event_for"]
