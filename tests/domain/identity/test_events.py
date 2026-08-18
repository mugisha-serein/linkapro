import uuid
from dataclasses import fields
from datetime import UTC, datetime

import pytest

from domain.identity.account import (
    UserActivated,
    UserDeactivated,
    UserLocked,
    UserRegistered,
    UserRestored,
    UserRole,
    UserSuspended,
    UserUnlocked,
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
from domain.identity.shared import InvalidSecurityReasonError, SecurityReason
from domain.identity.verification import (
    UserVerified,
    VerificationAttemptFailed,
    VerificationChallengeExpiredEvent,
    VerificationChallengeIssued,
    VerificationChallengeResent,
    VerificationChallengeSucceeded,
)


class TestIdentityEvents:
    def test_events_have_generated_event_id(self):
        event = UserRegistered(
            user_id=uuid.uuid4(),
            email=Email("user@example.com"),
            role=UserRole.PLANNER,
            occurred_at=datetime(2025, 1, 1, tzinfo=UTC),
        )

        assert isinstance(event.event_id, uuid.UUID)

    def test_events_do_not_define_secret_fields(self):
        forbidden_fragments = ("password", "token", "refresh", "secret", "totp")
        allowed_fields = {"auth_token_version"}
        event_types = [
            UserRegistered,
            UserLoggedIn,
            UserPasswordChanged,
            PasswordResetRequested,
            UserVerified,
            UserActivated,
            UserLocked,
            UserRestored,
            UserRoleChanged,
            UserOAuthLinked,
            UserDeactivated,
            UserSuspended,
            UserTwoFactorEnabled,
            UserTwoFactorDisabled,
            UserTwoFactorReplaced,
            UserUnlocked,
            VerificationAttemptFailed,
            VerificationChallengeExpiredEvent,
            VerificationChallengeIssued,
            VerificationChallengeResent,
            VerificationChallengeSucceeded,
        ]

        for event_type in event_types:
            event_field_names = {field.name for field in fields(event_type)}
            for field_name in event_field_names:
                if field_name in allowed_fields:
                    continue
                assert not any(
                    fragment in field_name for fragment in forbidden_fragments
                )

    def test_event_reason_is_security_reason(self):
        event = UserDeactivated(
            user_id=uuid.uuid4(),
            occurred_at=datetime(2025, 1, 1, tzinfo=UTC),
            reason="User requested closure",
        )
        assert isinstance(event.reason, SecurityReason)
        assert str(event.reason) == "User requested closure"

    def test_event_reason_rejects_secret_like_text(self):
        with pytest.raises(InvalidSecurityReasonError):
            UserPasswordChanged(
                user_id=uuid.uuid4(),
                occurred_at=datetime(2025, 1, 1, tzinfo=UTC),
                reason="rotated password after support request",
            )

    def test_auth_token_version_is_version_metadata_not_raw_token(self):
        event = UserPasswordChanged(
            user_id=uuid.uuid4(),
            occurred_at=datetime(2025, 1, 1, tzinfo=UTC),
            auth_token_version=3,
        )
        assert event.auth_token_version == 3
        assert isinstance(event.auth_token_version, int)
        assert "secret" not in repr(event).lower()
        assert "raw-token" not in repr(event)

    def test_password_reset_requested_is_metadata_only(self):
        event = PasswordResetRequested(
            user_id=uuid.uuid4(),
            email=Email("reset@example.com"),
            delivery_id=uuid.uuid4(),
            occurred_at=datetime(2025, 1, 1, tzinfo=UTC),
        )

        assert isinstance(event.event_id, uuid.UUID)
        assert event.email == Email("reset@example.com")
        event_field_names = {field.name for field in fields(PasswordResetRequested)}
        assert event_field_names == {
            "user_id",
            "email",
            "delivery_id",
            "occurred_at",
            "event_id",
        }
