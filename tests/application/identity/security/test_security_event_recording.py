"""Tests for the SecurityEvent recording dispatcher.

The dispatcher wraps the durable event outbox: every domain event is still
forwarded to the outbox, and security-relevant domain events additionally
produce an immutable SecurityEvent audit record.
"""

import uuid
from datetime import UTC, datetime

import pytest

from application.identity.shared.security_event_recording import (
    SecurityEventRecordingDispatcher,
    security_event_for,
)
from domain.identity.account import (
    UserActivated,
    UserDeactivated,
    UserEmailChanged,
    UserLocked,
    UserRegistered,
    UserRestored,
    UserSuspended,
    UserUnlocked,
    UserUsernameChanged,
)
from domain.identity.authentication import UserLoggedIn
from domain.identity.authorization import UserRoleChanged
from domain.identity.credentials import Email, UserPasswordChanged
from domain.identity.mfa import (
    UserTwoFactorDisabled,
    UserTwoFactorEnabled,
    UserTwoFactorReplaced,
)
from domain.identity.oauth import UserOAuthLinked
from domain.identity.recovery import PasswordResetRequested
from domain.identity.security import SecurityEventSeverity, SecurityEventType
from domain.identity.sessions import (
    RefreshTokenReplayDetected,
    RefreshTokenRotated,
    TokenFamilyRevoked,
)
from domain.identity.verification import UserVerified

_USER_ID = uuid.uuid4()
_OCCURRED = datetime(2025, 6, 1, 12, 0, 0, tzinfo=UTC)


class _RecordingOutbox:
    def __init__(self):
        self.events = []

    def dispatch(self, event):
        self.events.append(event)


class _RecordingRepo:
    def __init__(self):
        self.events = []

    def append(self, event):
        self.events.append(event)


class _DispatchedEvent:
    """Minimal stand-in for a domain event that carries the required fields."""

    def __init__(self, name):
        self.event_id = uuid.uuid4()
        self.user_id = _USER_ID
        self.occurred_at = _OCCURRED
        self.name = name


@pytest.mark.parametrize(
    ("domain_event", "expected_type", "expected_severity"),
    [
        (
            UserLoggedIn(user_id=_USER_ID, occurred_at=_OCCURRED),
            SecurityEventType.LOGIN_SUCCEEDED,
            SecurityEventSeverity.INFO,
        ),
        (
            UserPasswordChanged(user_id=_USER_ID, occurred_at=_OCCURRED),
            SecurityEventType.PASSWORD_CHANGED,
            SecurityEventSeverity.WARNING,
        ),
        (
            PasswordResetRequested(
                user_id=_USER_ID,
                email=Email("reset@example.com"),
                delivery_id=uuid.uuid4(),
                occurred_at=_OCCURRED,
            ),
            SecurityEventType.PASSWORD_RESET_REQUESTED,
            SecurityEventSeverity.WARNING,
        ),
        (
            UserEmailChanged(
                user_id=_USER_ID,
                previous_email=Email("old@example.com"),
                new_email=Email("new@example.com"),
                occurred_at=_OCCURRED,
            ),
            SecurityEventType.EMAIL_CHANGED,
            SecurityEventSeverity.WARNING,
        ),
        (
            UserVerified(user_id=_USER_ID, occurred_at=_OCCURRED),
            SecurityEventType.EMAIL_VERIFIED,
            SecurityEventSeverity.INFO,
        ),
        (
            UserUsernameChanged(
                user_id=_USER_ID,
                previous_username="old",
                new_username="new",
                occurred_at=_OCCURRED,
            ),
            SecurityEventType.USERNAME_CHANGED,
            SecurityEventSeverity.INFO,
        ),
        (
            UserTwoFactorEnabled(user_id=_USER_ID, occurred_at=_OCCURRED),
            SecurityEventType.MFA_ENABLED,
            SecurityEventSeverity.WARNING,
        ),
        (
            UserTwoFactorDisabled(user_id=_USER_ID, occurred_at=_OCCURRED),
            SecurityEventType.MFA_DISABLED,
            SecurityEventSeverity.CRITICAL,
        ),
        (
            UserTwoFactorReplaced(user_id=_USER_ID, occurred_at=_OCCURRED),
            SecurityEventType.MFA_REPLACED,
            SecurityEventSeverity.WARNING,
        ),
        (
            UserRoleChanged(
                user_id=_USER_ID,
                previous_role="planner",
                new_role="vendor",
                occurred_at=_OCCURRED,
            ),
            SecurityEventType.ROLE_CHANGED,
            SecurityEventSeverity.WARNING,
        ),
        (
            UserActivated(user_id=_USER_ID, occurred_at=_OCCURRED),
            SecurityEventType.ACCOUNT_ACTIVATED,
            SecurityEventSeverity.INFO,
        ),
        (
            UserDeactivated(user_id=_USER_ID, occurred_at=_OCCURRED),
            SecurityEventType.ACCOUNT_DEACTIVATED,
            SecurityEventSeverity.INFO,
        ),
        (
            UserSuspended(user_id=_USER_ID, reason="abuse", occurred_at=_OCCURRED),
            SecurityEventType.ACCOUNT_SUSPENDED,
            SecurityEventSeverity.WARNING,
        ),
        (
            UserRestored(user_id=_USER_ID, occurred_at=_OCCURRED),
            SecurityEventType.ACCOUNT_RESTORED,
            SecurityEventSeverity.INFO,
        ),
        (
            UserLocked(user_id=_USER_ID, occurred_at=_OCCURRED),
            SecurityEventType.ACCOUNT_LOCKED,
            SecurityEventSeverity.WARNING,
        ),
        (
            UserUnlocked(user_id=_USER_ID, occurred_at=_OCCURRED),
            SecurityEventType.ACCOUNT_UNLOCKED,
            SecurityEventSeverity.INFO,
        ),
        (
            UserOAuthLinked(
                user_id=_USER_ID, provider="google", occurred_at=_OCCURRED
            ),
            SecurityEventType.OAUTH_LINKED,
            SecurityEventSeverity.INFO,
        ),
        (
            TokenFamilyRevoked(
                token_family="fam",
                reason="logout",
                user_id=_USER_ID,
                occurred_at=_OCCURRED,
            ),
            SecurityEventType.ALL_SESSIONS_REVOKED,
            SecurityEventSeverity.WARNING,
        ),
        (
            RefreshTokenReplayDetected(
                token_family="fam", user_id=_USER_ID, occurred_at=_OCCURRED
            ),
            SecurityEventType.SESSION_REVOKED,
            SecurityEventSeverity.WARNING,
        ),
    ],
)
def test_domain_event_maps_to_security_event(domain_event, expected_type, expected_severity):
    security_event = security_event_for(domain_event)
    assert security_event is not None
    assert security_event.event_type is expected_type
    assert security_event.severity is expected_severity
    assert security_event.user_id == _USER_ID
    assert security_event.occurred_at == _OCCURRED


@pytest.mark.parametrize(
    "domain_event",
    [
        UserRegistered(
            user_id=_USER_ID,
            email=Email("new@example.com"),
            role="planner",
            occurred_at=_OCCURRED,
        ),
        RefreshTokenRotated(
            token_family="fam", user_id=_USER_ID, occurred_at=_OCCURRED
        ),
        _DispatchedEvent("SomeOtherEvent"),
    ],
)
def test_non_security_events_are_not_mapped(domain_event):
    assert security_event_for(domain_event) is None


def test_dispatcher_forwards_every_event_to_the_outbox():
    outbox = _RecordingOutbox()
    repo = _RecordingRepo()
    dispatcher = SecurityEventRecordingDispatcher(outbox, repo)

    dispatcher.dispatch(UserVerified(user_id=_USER_ID, occurred_at=_OCCURRED))
    dispatcher.dispatch(
        RefreshTokenRotated(
            token_family="fam", user_id=_USER_ID, occurred_at=_OCCURRED
        )
    )

    assert len(outbox.events) == 2


def test_dispatcher_records_only_mapped_events():
    outbox = _RecordingOutbox()
    repo = _RecordingRepo()
    dispatcher = SecurityEventRecordingDispatcher(outbox, repo)

    dispatcher.dispatch(UserTwoFactorReplaced(user_id=_USER_ID, occurred_at=_OCCURRED))
    dispatcher.dispatch(
        RefreshTokenRotated(
            token_family="fam", user_id=_USER_ID, occurred_at=_OCCURRED
        )
    )

    assert len(repo.events) == 1
    assert repo.events[0].event_type is SecurityEventType.MFA_REPLACED


def test_email_change_details_are_secret_free():
    security_event = security_event_for(
        UserEmailChanged(
            user_id=_USER_ID,
            previous_email=Email("old@example.com"),
            new_email=Email("new@example.com"),
            occurred_at=_OCCURRED,
            auth_token_version=7,
        )
    )
    assert security_event is not None
    assert dict(security_event.details) == {
        "previous_email": "old@example.com",
        "new_email": "new@example.com",
    }
    # The token version and any secret-shaped material must never leak into
    # the audit payload.
    assert "auth_token_version" not in security_event.details


def test_role_change_details_carry_roles():
    security_event = security_event_for(
        UserRoleChanged(
            user_id=_USER_ID,
            previous_role="planner",
            new_role="vendor",
            occurred_at=_OCCURRED,
        )
    )
    assert security_event is not None
    assert dict(security_event.details) == {
        "previous_role": "planner",
        "new_role": "vendor",
    }


def test_session_events_without_user_id_are_skipped():
    # TokenFamilyRevoked may be emitted without a resolvable user (e.g. the
    # family is gone); there is nothing to attribute the audit record to.
    assert (
        security_event_for(
            TokenFamilyRevoked(
                token_family="fam", reason="x", occurred_at=_OCCURRED
            )
        )
        is None
    )
