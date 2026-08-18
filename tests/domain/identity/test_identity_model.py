"""Tests for the identity model: the Identity entity, Username value object,
Authenticator, SecurityEvent, Resource scoping, and the User aggregate wiring
(email/username are mutable identifiers — never the identity key)."""

import uuid
from datetime import UTC, datetime

import pytest
from freezegun import freeze_time

from domain.identity import (
    AccountStatus,
    Authenticator,
    AuthenticatorAlreadyExists,
    AuthenticatorPolicy,
    AuthenticatorType,
    Email,
    Identity,
    InvalidResourceError,
    InvalidUsernameError,
    PasswordHash,
    Resource,
    ResourcePermission,
    SecurityEvent,
    SecurityEventSeverity,
    SecurityEventType,
    User,
    UserEmailChanged,
    Username,
    UserRole,
    UserUsernameChanged,
    UserVerified,
    VerificationCode,
    VerificationPolicy,
    VerificationPurpose,
    permission_covers,
    severity_for,
)
from domain.identity.credentials import InvalidEmailError

_CODE_KEY = b"test-verification-code-hmac-key"


def _user(**overrides) -> User:
    kwargs = {
        "id": uuid.uuid4(),
        "email": Email("test@example.com"),
        "password_hash": PasswordHash("hash"),
        "first_name": "John",
        "last_name": "Doe",
        "role": UserRole.PLANNER,
    }
    kwargs.update(overrides)
    return User(**kwargs)


def _succeeded_email_challenge(user_id: uuid.UUID):
    code = VerificationCode("123456")
    policy = VerificationPolicy(code_key=_CODE_KEY)
    challenge = policy.issue_challenge(
        user_id=user_id,
        purpose=VerificationPurpose.EMAIL,
        code=code,
    )
    policy.verify_challenge(challenge, code)
    challenge.pull_events()
    return challenge


class TestUsername:
    def test_valid_username(self):
        assert Username("alice").value == "alice"
        assert Username("alice.smith-01").value == "alice.smith-01"

    def test_normalizes_case_and_whitespace(self):
        assert Username("  Alice_Smith ").value == "alice_smith"

    @pytest.mark.parametrize(
        "invalid",
        [
            "ab",  # too short
            "a" * 31,  # too long
            "",  # empty
            "  ",  # blank
            "al ice",  # space inside
            "_alice",  # leading separator
            "alice_",  # trailing separator
            "al--ice",  # consecutive separators
            "al..ice",
            "alice@example",  # illegal character
            "Alice-Émile",  # non-ascii
        ],
    )
    def test_invalid_usernames_are_rejected(self, invalid):
        with pytest.raises(InvalidUsernameError):
            Username(invalid)

    def test_boundary_lengths_are_accepted(self):
        assert Username("abc").value == "abc"
        assert Username("a" * 30).value == "a" * 30


class TestIdentity:
    def test_holds_mutable_email_and_verification_flag(self):
        identity = Identity(
            user_id=uuid.uuid4(),
            email=Email("first@example.com"),
            email_verified=True,
        )
        assert str(identity.email) == "first@example.com"
        assert identity.email_verified is True

    def test_change_email_updates_identifier_and_clears_verification(self):
        identity = Identity(
            user_id=uuid.uuid4(),
            email=Email("first@example.com"),
            email_verified=True,
        )
        with freeze_time("2025-06-01 12:00:00"):
            changed = identity.change_email(Email("second@example.com"))
        assert changed is True
        assert str(identity.email) == "second@example.com"
        assert identity.email_verified is False
        assert identity.email_changed_at == datetime(2025, 6, 1, 12, 0, tzinfo=UTC)

    def test_change_email_to_same_address_is_noop(self):
        identity = Identity(
            user_id=uuid.uuid4(),
            email=Email("same@example.com"),
            email_verified=True,
        )
        assert identity.change_email(Email("same@example.com")) is False
        assert identity.email_verified is True
        assert identity.email_changed_at is None

    def test_verify_email_marks_current_address_verified(self):
        identity = Identity(
            user_id=uuid.uuid4(),
            email=Email("first@example.com"),
        )
        identity.verify_email()
        assert identity.email_verified is True

    def test_set_and_clear_username(self):
        identity = Identity(
            user_id=uuid.uuid4(),
            email=Email("test@example.com"),
        )
        assert identity.set_username(" alice ") is True
        assert identity.username == Username("alice")
        assert identity.username_changed_at is not None
        assert identity.set_username("alice") is False  # no-op
        assert identity.set_username(None) is True
        assert identity.username is None

    def test_username_coerced_from_string_on_construction(self):
        identity = Identity(
            user_id=uuid.uuid4(),
            email=Email("test@example.com"),
            username="bob",
        )
        assert isinstance(identity.username, Username)

    def test_set_username_accepts_username_value_object(self):
        identity = Identity(
            user_id=uuid.uuid4(),
            email=Email("test@example.com"),
        )
        assert identity.set_username(Username("carol")) is True
        assert identity.username == Username("carol")
        assert identity.username.value == "carol"

    def test_invalid_username_rejected_on_construction(self):
        with pytest.raises(InvalidUsernameError):
            Identity(
                user_id=uuid.uuid4(),
                email=Email("test@example.com"),
                username="x",
            )

    @pytest.mark.parametrize(
        "field_name", ["created_at", "email_changed_at", "username_changed_at"]
    )
    def test_naive_datetimes_are_rejected(self, field_name):
        kwargs = {
            "user_id": uuid.uuid4(),
            "email": Email("test@example.com"),
            field_name: datetime(2025, 1, 1),  # noqa: DTZ001 - naive input must be rejected
        }
        with pytest.raises(ValueError, match="timezone-aware"):
            Identity(**kwargs)


class TestAuthenticator:
    def test_coerces_type_and_requires_aware_datetimes(self):
        auth = Authenticator(
            id=uuid.uuid4(),
            user_id=uuid.uuid4(),
            type="totp",
            created_at=datetime(2025, 1, 1, tzinfo=UTC),
        )
        assert auth.type is AuthenticatorType.TOTP
        assert auth.is_enabled is True

    def test_naive_created_at_is_rejected(self):
        with pytest.raises(ValueError, match="timezone-aware"):
            Authenticator(
                id=uuid.uuid4(),
                user_id=uuid.uuid4(),
                type=AuthenticatorType.TOTP,
                created_at=datetime(2025, 1, 1),  # noqa: DTZ001 - naive input must be rejected
            )

    def test_disable_and_enable_are_functional(self):
        auth = Authenticator(
            id=uuid.uuid4(),
            user_id=uuid.uuid4(),
            type=AuthenticatorType.TOTP,
            created_at=datetime(2025, 1, 1, tzinfo=UTC),
        )
        disabled = auth.disable()
        assert disabled is not auth
        assert disabled.is_enabled is False
        assert auth.is_enabled is True  # original untouched
        assert disabled.disable() is disabled  # idempotent
        re_enabled = disabled.enable()
        assert re_enabled.is_enabled is True

    def test_mark_used_stamps_timestamp(self):
        auth = Authenticator(
            id=uuid.uuid4(),
            user_id=uuid.uuid4(),
            type=AuthenticatorType.PASSWORD,
            created_at=datetime(2025, 1, 1, tzinfo=UTC),
        )
        used = auth.mark_used(datetime(2025, 2, 1, tzinfo=UTC))
        assert used.last_used_at == datetime(2025, 2, 1, tzinfo=UTC)
        assert auth.last_used_at is None

    def test_mark_used_rejects_naive_time(self):
        auth = Authenticator(
            id=uuid.uuid4(),
            user_id=uuid.uuid4(),
            type=AuthenticatorType.PASSWORD,
            created_at=datetime(2025, 1, 1, tzinfo=UTC),
        )
        with pytest.raises(ValueError, match="timezone-aware"):
            auth.mark_used(datetime(2025, 2, 1))  # noqa: DTZ001 - naive input must be rejected


class TestAuthenticatorPolicy:
    def test_singleton_types_cannot_duplicate(self):
        with pytest.raises(AuthenticatorAlreadyExists):
            AuthenticatorPolicy.ensure_can_register(
                new_type=AuthenticatorType.TOTP,
                existing_types={AuthenticatorType.TOTP},
            )
        with pytest.raises(AuthenticatorAlreadyExists):
            AuthenticatorPolicy.ensure_can_register(
                new_type="password",
                existing_types={AuthenticatorType.PASSWORD},
            )

    def test_multi_instance_types_are_registerable(self):
        AuthenticatorPolicy.ensure_can_register(
            new_type=AuthenticatorType.OAUTH,
            existing_types={AuthenticatorType.OAUTH, AuthenticatorType.PASSWORD},
        )
        AuthenticatorPolicy.ensure_can_register(
            new_type=AuthenticatorType.RECOVERY_CODE,
            existing_types=set(),
        )

    def test_can_register_is_a_boolean_query(self):
        assert (
            AuthenticatorPolicy.can_register(
                new_type=AuthenticatorType.PASSWORD,
                existing_types={AuthenticatorType.TOTP},
            )
            is True
        )
        assert (
            AuthenticatorPolicy.can_register(
                new_type=AuthenticatorType.PASSWORD,
                existing_types={AuthenticatorType.PASSWORD},
            )
            is False
        )


class TestSecurityEvent:
    def test_default_severity_derived_from_event_type(self):
        event = SecurityEvent(
            user_id=uuid.uuid4(),
            event_type=SecurityEventType.MFA_DISABLED,
            occurred_at=datetime(2025, 1, 1, tzinfo=UTC),
        )
        assert event.severity is SecurityEventSeverity.CRITICAL
        assert (
            severity_for(SecurityEventType.LOGIN_FAILED)
            is SecurityEventSeverity.WARNING
        )
        assert severity_for("login_succeeded") is SecurityEventSeverity.INFO

    def test_mfa_replaced_defaults_to_warning(self):
        """Replacing the enrolled authenticator keeps MFA enabled (unlike
        MFA_DISABLED, which is CRITICAL), but is still security-relevant:
        every live session is invalidated by the replacement."""
        event = SecurityEvent(
            user_id=uuid.uuid4(),
            event_type=SecurityEventType.MFA_REPLACED,
            occurred_at=datetime(2025, 1, 1, tzinfo=UTC),
        )
        assert event.event_type is SecurityEventType.MFA_REPLACED
        assert event.severity is SecurityEventSeverity.WARNING
        assert (
            severity_for(SecurityEventType.MFA_REPLACED)
            is SecurityEventSeverity.WARNING
        )

    def test_explicit_severity_overrides_default(self):
        event = SecurityEvent(
            user_id=uuid.uuid4(),
            event_type=SecurityEventType.LOGIN_FAILED,
            occurred_at=datetime(2025, 1, 1, tzinfo=UTC),
            severity="info",
        )
        assert event.severity is SecurityEventSeverity.INFO

    def test_event_type_coerced_from_string(self):
        event = SecurityEvent(
            user_id=uuid.uuid4(),
            event_type="password_changed",
            occurred_at=datetime(2025, 1, 1, tzinfo=UTC),
        )
        assert event.event_type is SecurityEventType.PASSWORD_CHANGED

    def test_details_are_read_only(self):
        details = {"attempt": 3, "ip": "10.0.0.1"}
        event = SecurityEvent(
            user_id=uuid.uuid4(),
            event_type=SecurityEventType.LOGIN_FAILED,
            occurred_at=datetime(2025, 1, 1, tzinfo=UTC),
            details=details,
        )
        assert dict(event.details) == details
        with pytest.raises(TypeError):
            event.details["attempt"] = 4  # type: ignore[index]

    def test_naive_occurred_at_is_rejected(self):
        with pytest.raises(ValueError, match="timezone-aware"):
            SecurityEvent(
                user_id=uuid.uuid4(),
                event_type=SecurityEventType.LOGIN_SUCCEEDED,
                occurred_at=datetime(2025, 1, 1),  # noqa: DTZ001 - naive input must be rejected
            )

    def test_generates_id_and_never_mutates(self):
        event = SecurityEvent(
            user_id=uuid.uuid4(),
            event_type=SecurityEventType.LOGIN_SUCCEEDED,
            occurred_at=datetime(2025, 1, 1, tzinfo=UTC),
        )
        assert event.id is not None
        with pytest.raises(AttributeError):
            event.event_type = SecurityEventType.LOGOUT  # type: ignore[misc]


class TestResourceScoping:
    def test_resource_validation(self):
        assert Resource("identity.user").type == "identity.user"
        assert Resource("events.guest", "g-1").resource_id == "g-1"
        # Type is normalized to lowercase (like Email/Username).
        assert Resource("Identity.User").type == "identity.user"
        with pytest.raises(InvalidResourceError):
            Resource("user_1")  # underscore not allowed in type
        with pytest.raises(InvalidResourceError):
            Resource("1user")  # must start with a letter
        with pytest.raises(InvalidResourceError):
            Resource("identity.user", "  ")

    def test_resource_permission_coerces_permission(self):
        grant = ResourcePermission("identity.administer_account")
        assert grant.permission.value == "identity.administer_account"

    def test_global_grant_covers_any_resource(self):
        grants = [ResourcePermission("identity.administer_account")]
        assert (
            permission_covers(
                grants,
                permission="identity.administer_account",
                resource=Resource("identity.user", "u-1"),
            )
            is True
        )

    def test_type_wide_grant_covers_instances_of_the_type(self):
        grants = [
            ResourcePermission("identity.administer_account", Resource("identity.user"))
        ]
        assert (
            permission_covers(
                grants,
                permission="identity.administer_account",
                resource=Resource("identity.user", "u-1"),
            )
            is True
        )
        assert (
            permission_covers(
                grants,
                permission="identity.administer_account",
                resource=Resource("events.guest", "g-1"),
            )
            is False
        )

    def test_instance_grant_covers_only_that_instance(self):
        grants = [
            ResourcePermission(
                "identity.administer_account",
                Resource("identity.user", "u-1"),
            )
        ]
        assert (
            permission_covers(
                grants,
                permission="identity.administer_account",
                resource=Resource("identity.user", "u-1"),
            )
            is True
        )
        assert (
            permission_covers(
                grants,
                permission="identity.administer_account",
                resource=Resource("identity.user", "u-2"),
            )
            is False
        )

    def test_permission_must_match(self):
        grants = [ResourcePermission("identity.assign_user_role")]
        assert (
            permission_covers(
                grants,
                permission="identity.administer_account",
            )
            is False
        )


class TestUserIdentityWiring:
    def test_email_and_username_are_exposed_through_identity(self):
        user = _user(username="alice")
        assert user.email == Email("test@example.com")
        assert user.username == Username("alice")
        assert user.identity.user_id == user.id

    def test_email_is_not_directly_writable(self):
        user = _user()
        with pytest.raises(AttributeError, match="change_email"):
            user.email = Email("other@example.com")  # type: ignore[misc]
        assert user.email == Email("test@example.com")

    def test_identity_cannot_be_reassigned(self):
        user = _user()
        with pytest.raises(AttributeError, match="User mutator"):
            user.identity = object()  # type: ignore[assignment]
        assert isinstance(user.identity, Identity)

    def test_change_email_updates_identifier_and_drops_verification(self):
        user = _user(is_verified=True, auth_token_version=3)
        assert user.status is AccountStatus.ACTIVE
        with freeze_time("2025-06-01 12:00:00"):
            user.change_email(Email("new@example.com"))

        assert user.email == Email("new@example.com")
        assert user.status is AccountStatus.PENDING_VERIFICATION
        assert user.is_verified is False
        assert user.identity.email_verified is False
        assert user.auth_token_version == 4  # every live session is invalidated
        assert user.updated_at == datetime(2025, 6, 1, 12, 0, tzinfo=UTC)
        events = user.pull_events()
        assert len(events) == 1
        assert isinstance(events[0], UserEmailChanged)
        assert events[0].previous_email == Email("test@example.com")
        assert events[0].new_email == Email("new@example.com")
        assert events[0].auth_token_version == 4

    def test_change_email_preserves_restriction_dimension(self):
        user = _user()
        user.suspend("spam signup")
        user.pull_events()
        assert user.status is AccountStatus.SUSPENDED_PENDING_VERIFICATION

        user.change_email(Email("new@example.com"))

        assert user.status is AccountStatus.SUSPENDED_PENDING_VERIFICATION
        assert user.is_active is False
        assert user.identity.email_verified is False

    def test_change_email_to_same_address_is_noop(self):
        user = _user(is_verified=True, auth_token_version=2)
        user.change_email(Email("test@example.com"))
        assert user.status is AccountStatus.ACTIVE
        assert user.auth_token_version == 2
        assert user.pull_events() == []

    def test_change_email_requires_valid_email(self):
        user = _user()
        with pytest.raises(InvalidEmailError):
            user.change_email(Email("not-an-email"))

    def test_changed_email_must_be_reverified_before_login(self):
        user = _user(is_verified=True)
        user.change_email(Email("new@example.com"))
        assert user.is_verified is False

        user.mark_verified(challenge=_succeeded_email_challenge(user.id))

        assert user.status is AccountStatus.ACTIVE
        assert user.identity.email_verified is True
        events = user.pull_events()
        assert isinstance(events[-1], UserVerified)

    def test_set_username_records_event_without_token_rotation(self):
        user = _user(auth_token_version=5)
        user.set_username("alice")

        assert user.username == Username("alice")
        assert user.identity.username_changed_at is not None
        assert user.auth_token_version == 5  # username is not an auth factor
        events = user.pull_events()
        assert len(events) == 1
        assert isinstance(events[0], UserUsernameChanged)
        assert events[0].previous_username is None
        assert events[0].new_username == "alice"

    def test_set_username_replace_and_clear(self):
        user = _user()
        user.set_username("alice")
        user.set_username("alice2")
        user.set_username(None)
        events = user.pull_events()
        assert [event.new_username for event in events] == ["alice", "alice2", None]
        assert [event.previous_username for event in events] == [
            None,
            "alice",
            "alice2",
        ]
        assert user.username is None

    def test_set_username_same_value_is_noop(self):
        user = _user(username="alice")
        user.set_username("alice")
        assert user.pull_events() == []

    def test_set_username_rejects_invalid_username(self):
        user = _user()
        with pytest.raises(InvalidUsernameError):
            user.set_username("x")
        assert user.username is None
        assert user.pull_events() == []

    def test_register_new_builds_identity_with_matching_verification(self):
        user = User.register_new(
            id=uuid.uuid4(),
            email=Email("test@example.com"),
            password_hash=PasswordHash("hash"),
            first_name="John",
            last_name="Doe",
            role=UserRole.PLANNER,
            is_verified=True,
        )
        assert user.identity.email_verified is True
        assert user.is_verified is True

    def test_rehydrate_round_trips_username_and_identity(self):
        user_id = uuid.uuid4()
        user = User.rehydrate(
            id=user_id,
            email=Email("test@example.com"),
            password_hash=PasswordHash("hash"),
            first_name="John",
            last_name="Doe",
            role=UserRole.PLANNER,
            is_active=True,
            is_verified=True,
            username="alice",
            created_at=datetime(2024, 1, 1, tzinfo=UTC),
            updated_at=datetime(2024, 1, 1, tzinfo=UTC),
        )
        assert user.identity.user_id == user_id
        assert user.username == Username("alice")
        assert user.identity.email_verified is True
        assert user.status is AccountStatus.ACTIVE

    def test_equality_tracks_the_email_through_identity(self):
        user_id = uuid.uuid4()
        stamp = datetime(2025, 1, 1, tzinfo=UTC)
        user_a = _user(
            id=user_id,
            email=Email("a@example.com"),
            created_at=stamp,
            updated_at=stamp,
        )
        user_b = _user(
            id=user_id,
            email=Email("b@example.com"),
            created_at=stamp,
            updated_at=stamp,
        )
        user_c = _user(
            id=user_id,
            email=Email("a@example.com"),
            created_at=stamp,
            updated_at=stamp,
        )
        # Same UUID and lifecycle, different email → unequal (the email lives
        # on the Identity record, which is compared with the aggregate).
        assert user_a != user_b
        # Same UUID and same email → equal.
        assert user_a == user_c
