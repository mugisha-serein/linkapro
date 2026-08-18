"""Identity account aggregate.

The identity ``User`` aggregate remains a mutable dataclass for now because its
repository and application handlers persist in-place state changes directly.
Vendor aggregates moved to a stricter immutable/candidate-transition style, but
changing identity to that model is a larger migration; keeping this note makes
the difference intentional rather than architectural drift.

T1: the aggregate focuses on account state + events. All status-transition
rules live in ``AccountStatusPolicy``, and the subdomain policy collaborators
(``VerificationPolicy``, ``RoleAssignmentPolicy``, ``MfaMethodPolicy``) are injected
with module-level defaults so the aggregate never constructs or imports them
at call time.

Load-order note: the module-level subdomain imports below are cycle-free only
because ``domain/identity/account/__init__.py`` binds the leaf symbols
(``AccountStatus``, account errors, ``UserRole``) before importing this module
— keep that invariant in mind when adding imports here.
"""

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import ClassVar

from domain.identity.authentication import UserLoggedIn
from domain.identity.authorization import (
    RoleAssignmentContext,
    RoleAssignmentPolicy,
    UserRoleChanged,
)
from domain.identity.credentials import (
    Email,
    PasswordChangePolicy,
    PasswordHash,
    UserPasswordChanged,
)
from domain.identity.identity import Identity, Username
from domain.identity.mfa import (
    MfaMethod,
    MfaMethodPolicy,
    UserTwoFactorDisabled,
    UserTwoFactorEnabled,
    UserTwoFactorReplaced,
)
from domain.identity.oauth import UserOAuthLinked
from domain.identity.shared.aggregate_root import AggregateRoot
from domain.identity.shared.clock import SystemClock
from domain.identity.shared.security_reason import SecurityReason
from domain.identity.verification import (
    UserVerified,
    VerificationPolicy,
    VerificationPurpose,
)

from .account_events import (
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
from .account_role import UserRole
from .account_status_policy import AccountStatus, AccountStatusPolicy
from .person_name import PersonName

_system_clock = SystemClock()


def _now_or_system(now: datetime | None) -> datetime:
    return now if now is not None else _system_clock.now()


# Default policy collaborators. Module-level singletons: the aggregate treats
# them as injected dependencies (overridable per instance for tests) and never
# constructs them inside mutators.
_DEFAULT_VERIFICATION_POLICY = VerificationPolicy()
_DEFAULT_ROLE_ASSIGNMENT_POLICY = RoleAssignmentPolicy()
_DEFAULT_MFA_METHOD_POLICY = MfaMethodPolicy()


@dataclass(init=False)
class User(AggregateRoot):
    _PROTECTED_MUTATION_FIELDS: ClassVar[frozenset[str]] = frozenset(
        {
            "role",
            "status",
            "is_active",
            "is_verified",
            "password_hash",
            "auth_token_version",
            "two_factor_enabled",
            "identity",
        }
    )

    id: uuid.UUID
    identity: Identity
    password_hash: PasswordHash | None
    first_name: str
    last_name: str
    role: UserRole
    two_factor_enabled: bool = False
    auth_token_version: int = 0
    status: AccountStatus = AccountStatus.PENDING_VERIFICATION
    created_at: datetime = field(default_factory=_system_clock.now)
    updated_at: datetime = field(default_factory=_system_clock.now)
    last_login: datetime | None = None
    verification_policy: VerificationPolicy = field(
        init=False,
        default=_DEFAULT_VERIFICATION_POLICY,
        compare=False,
        repr=False,
    )
    role_assignment_policy: RoleAssignmentPolicy = field(
        init=False,
        default=_DEFAULT_ROLE_ASSIGNMENT_POLICY,
        compare=False,
        repr=False,
    )
    mfa_policy: MfaMethodPolicy = field(
        init=False,
        default=_DEFAULT_MFA_METHOD_POLICY,
        compare=False,
        repr=False,
    )

    def __init__(
        self,
        *,
        id: uuid.UUID,
        email: Email,
        password_hash: PasswordHash | None,
        first_name: str,
        last_name: str,
        role: UserRole | str,
        two_factor_enabled: bool = False,
        auth_token_version: int = 0,
        status: AccountStatus | str | None = None,
        is_active: bool = True,
        is_verified: bool = False,
        created_at: datetime | None = None,
        updated_at: datetime | None = None,
        last_login: datetime | None = None,
        username: Username | str | None = None,
        identity: Identity | None = None,
        verification_policy: VerificationPolicy | None = None,
        role_assignment_policy: RoleAssignmentPolicy | None = None,
        mfa_policy: MfaMethodPolicy | None = None,
    ) -> None:
        object.__setattr__(self, "_events", [])
        object.__setattr__(self, "_hydrating", True)
        object.__setattr__(self, "id", id)
        object.__setattr__(
            self,
            "status",
            AccountStatus(status)
            if status is not None
            else AccountStatusPolicy.from_legacy_flags(
                is_active=is_active,
                is_verified=is_verified,
            ),
        )
        object.__setattr__(self, "created_at", created_at or _system_clock.now())
        object.__setattr__(self, "updated_at", updated_at or _system_clock.now())
        if identity is not None:
            object.__setattr__(self, "identity", identity)
        else:
            # The email (and optional username) live on the Identity record,
            # not on the aggregate. User.id is the immutable identity key; the
            # email is mutable (change_email) and must be re-verified after a
            # change (mark_verified). email_verified mirrors the verified
            # dimension of the status, kept in sync by the mutators.
            object.__setattr__(
                self,
                "identity",
                Identity(
                    user_id=id,
                    email=email,
                    username=username,
                    email_verified=AccountStatusPolicy.is_verified(self.status),
                    created_at=self.created_at,
                ),
            )
        object.__setattr__(self, "password_hash", password_hash)
        object.__setattr__(self, "first_name", first_name)
        object.__setattr__(self, "last_name", last_name)
        object.__setattr__(self, "role", role)
        object.__setattr__(self, "two_factor_enabled", two_factor_enabled)
        object.__setattr__(self, "auth_token_version", auth_token_version)
        object.__setattr__(self, "last_login", last_login)
        object.__setattr__(
            self,
            "verification_policy",
            verification_policy
            if verification_policy is not None
            else _DEFAULT_VERIFICATION_POLICY,
        )
        object.__setattr__(
            self,
            "role_assignment_policy",
            role_assignment_policy
            if role_assignment_policy is not None
            else _DEFAULT_ROLE_ASSIGNMENT_POLICY,
        )
        object.__setattr__(
            self,
            "mfa_policy",
            mfa_policy if mfa_policy is not None else _DEFAULT_MFA_METHOD_POLICY,
        )
        self.__post_init__()

    def __setattr__(self, name: str, value) -> None:
        if (
            name in self._PROTECTED_MUTATION_FIELDS
            and "_events" in self.__dict__
            and not self.__dict__.get("_hydrating", True)
        ):
            raise AttributeError(f"{name} must be changed through a User mutator")
        super().__setattr__(name, value)

    def __post_init__(self) -> None:
        try:
            self.role = UserRole(self.role)
            self.status = AccountStatus(self.status)
            name = PersonName(self.first_name, self.last_name)
            self.first_name = name.first_name
            self.last_name = name.last_name
            if self.auth_token_version < 0:
                raise ValueError("Auth token version cannot be negative")
            self._validate_timezone_aware(self.created_at, "created_at")
            self._validate_timezone_aware(self.updated_at, "updated_at")
            if self.last_login is not None:
                self._validate_timezone_aware(self.last_login, "last_login")
        finally:
            object.__setattr__(self, "_hydrating", False)

    @property
    def is_active(self) -> bool:
        return AccountStatusPolicy.is_active(self.status)

    @property
    def is_verified(self) -> bool:
        return AccountStatusPolicy.is_verified(self.status)

    @property
    def email(self) -> Email:
        """The account's current email identifier.

        Mutable via ``change_email()`` — the email is not the identity key.
        """
        return self.identity.email

    @email.setter
    def email(self, value: object) -> None:
        raise AttributeError("email must be changed through the change_email() mutator")

    @property
    def username(self) -> Username | None:
        """The account's optional username identifier (set via set_username())."""
        return self.identity.username

    @staticmethod
    def _validate_timezone_aware(value: datetime, field_name: str) -> None:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError(f"{field_name} must be timezone-aware")

    @classmethod
    def register_new(
        cls,
        *,
        id: uuid.UUID,
        email: Email,
        password_hash: PasswordHash | None,
        first_name: str,
        last_name: str,
        role: UserRole,
        is_verified: bool = False,
        now: datetime | None = None,
    ) -> "User":
        role = UserRole(role)
        if not role.can_self_register():
            raise ValueError("Role cannot self-register")
        occurred_at = _now_or_system(now)
        user = cls(
            id=id,
            email=email,
            password_hash=password_hash,
            first_name=first_name,
            last_name=last_name,
            role=role,
            status=AccountStatus.ACTIVE
            if is_verified
            else AccountStatus.PENDING_VERIFICATION,
            created_at=occurred_at,
            updated_at=occurred_at,
        )
        user._record_event(
            UserRegistered(
                user_id=user.id,
                email=user.email,
                role=user.role,
                occurred_at=user.created_at,
            )
        )
        return user

    @classmethod
    def rehydrate(
        cls,
        *,
        id: uuid.UUID,
        email: Email,
        password_hash: PasswordHash | None,
        first_name: str,
        last_name: str,
        role: UserRole | str,
        two_factor_enabled: bool = False,
        auth_token_version: int = 0,
        status: AccountStatus | str | None = None,
        is_active: bool = True,
        is_verified: bool = False,
        created_at: datetime,
        updated_at: datetime,
        last_login: datetime | None = None,
        username: Username | str | None = None,
        verification_policy: VerificationPolicy | None = None,
        role_assignment_policy: RoleAssignmentPolicy | None = None,
        mfa_policy: MfaMethodPolicy | None = None,
    ) -> "User":
        return cls(
            id=id,
            email=email,
            password_hash=password_hash,
            first_name=first_name,
            last_name=last_name,
            role=role,
            two_factor_enabled=two_factor_enabled,
            auth_token_version=auth_token_version,
            status=status,
            is_active=is_active,
            is_verified=is_verified,
            created_at=created_at,
            updated_at=updated_at,
            last_login=last_login,
            username=username,
            verification_policy=verification_policy,
            role_assignment_policy=role_assignment_policy,
            mfa_policy=mfa_policy,
        )

    def rotate_auth_token_version(self, now: datetime | None = None) -> None:
        object.__setattr__(self, "auth_token_version", self.auth_token_version + 1)
        self.updated_at = _now_or_system(now)

    def change_password(
        self,
        new_password_hash: PasswordHash,
        now: datetime | None = None,
        *,
        policy: PasswordChangePolicy | None = None,
    ) -> None:
        """Update password hash and record change.

        ``policy`` carries the optional password-reuse check (history,
        candidate, verifier) as a single collaborator; when omitted, no reuse
        check is performed.
        """
        occurred_at = _now_or_system(now)
        if policy is not None:
            policy.ensure_not_reused()
        object.__setattr__(self, "password_hash", new_password_hash)
        self.rotate_auth_token_version(occurred_at)
        self._record_event(
            UserPasswordChanged(
                user_id=self.id,
                occurred_at=self.updated_at,
                auth_token_version=self.auth_token_version,
            )
        )

    def mark_verified(self, *, challenge, now: datetime | None = None) -> None:
        """Mark the account's email as verified.

        Auth-token-version policy: deliberately does NOT rotate
        ``auth_token_version`` (unlike deactivate/suspend/lock/restore/
        unlock). Rationale: an unverified account can never have live tokens —
        authentication requires ``ACTIVE`` + verified status
        (``ensure_authentication_allowed``), so no access/refresh token could
        have been issued pre-verification, and there is nothing to invalidate.
        If that invariant ever changes (e.g. tokens issued to pending accounts),
        mark_verified must rotate to keep the version a reliable revocation
        clock.
        """
        if self.is_verified:
            return
        self.verification_policy.ensure_terminal_challenge_succeeded(
            challenge,
            purpose=VerificationPurpose.EMAIL,
        )
        occurred_at = _now_or_system(now)
        # Email verification satisfies the "verified" dimension only. If the
        # account is currently restricted (suspended/locked before it verified),
        # it stays restricted; the admin restriction is not auto-lifted by a
        # user clicking a verification link.
        object.__setattr__(
            self,
            "status",
            AccountStatusPolicy.next_status_after_verification(self.status),
        )
        # The status's verified dimension and the identity's email_verified
        # flag are two views of the same fact; keep them in sync here (they
        # are also synced on construction and change_email).
        self.identity.verify_email()
        self.updated_at = occurred_at
        self._record_event(
            UserVerified(
                user_id=self.id,
                occurred_at=self.updated_at,
                auth_token_version=self.auth_token_version,
            )
        )

    def change_email(
        self,
        new_email: Email,
        now: datetime | None = None,
        *,
        reason: SecurityReason | str | None = None,
        verification_challenge_id: uuid.UUID | None = None,
    ) -> None:
        """Change the account's email identifier.

        The email is NOT the identity key — ``id`` (the immutable UUID) is —
        so it may change. A change drops the verified dimension (the new
        address must be re-verified via ``mark_verified``) and rotates
        ``auth_token_version`` so every live session is invalidated.
        """
        if new_email == self.email:
            return
        occurred_at = _now_or_system(now)
        previous_email = self.email
        self.identity.change_email(new_email, now=occurred_at)
        object.__setattr__(
            self,
            "status",
            AccountStatusPolicy.next_status_after_email_change(status=self.status),
        )
        self.rotate_auth_token_version(occurred_at)
        self._record_event(
            UserEmailChanged(
                user_id=self.id,
                previous_email=previous_email,
                new_email=new_email,
                reason=reason,
                verification_challenge_id=verification_challenge_id,
                occurred_at=self.updated_at,
                auth_token_version=self.auth_token_version,
            )
        )

    def reconcile_email(
        self,
        new_email: Email,
        now: datetime | None = None,
        *,
        reason: SecurityReason | str | None = None,
    ) -> None:
        """Sync the account email to a trusted provider identity's address.

        Used when a linked Google identity's email changes: the provider has
        already verified the address, so the verified dimension is KEPT (the
        account does not fall back to pending verification). ``auth_token_version``
        still rotates so every live session must re-authenticate against the
        new identifier.
        """
        if new_email == self.email:
            return
        occurred_at = _now_or_system(now)
        previous_email = self.email
        self.identity.change_email(new_email, now=occurred_at)
        # The provider verified the address; do not drop the verified
        # dimension (unlike a user-initiated change_email).
        self.identity.verify_email()
        self.rotate_auth_token_version(occurred_at)
        self._record_event(
            UserEmailChanged(
                user_id=self.id,
                previous_email=previous_email,
                new_email=new_email,
                reason=reason,
                occurred_at=self.updated_at,
                auth_token_version=self.auth_token_version,
            )
        )

    def set_username(
        self,
        username: Username | str | None,
        now: datetime | None = None,
    ) -> None:
        """Set, replace, or clear (``None``) the optional username identifier.

        Username is not an authentication factor in this system, so this does
        NOT rotate ``auth_token_version`` (unlike email changes). Uniqueness
        is enforced at the persistence layer, not in the aggregate.
        """
        occurred_at = _now_or_system(now)
        previous_username = (
            None if self.identity.username is None else self.identity.username.value
        )
        if not self.identity.set_username(username, now=occurred_at):
            return
        self.updated_at = occurred_at
        new_username = (
            None if self.identity.username is None else self.identity.username.value
        )
        self._record_event(
            UserUsernameChanged(
                user_id=self.id,
                previous_username=previous_username,
                new_username=new_username,
                occurred_at=self.updated_at,
            )
        )

    def deactivate(
        self,
        now: datetime | None = None,
        *,
        actor_user_id: uuid.UUID | None = None,
        reason: object | None = None,
    ) -> None:
        if self.status in {
            AccountStatus.DEACTIVATED,
            AccountStatus.DEACTIVATED_PENDING_VERIFICATION,
        }:
            return
        occurred_at = _now_or_system(now)
        object.__setattr__(
            self,
            "status",
            AccountStatusPolicy.next_status_after_deactivation(status=self.status),
        )
        self.rotate_auth_token_version(occurred_at)
        self._record_event(
            UserDeactivated(
                user_id=self.id,
                actor_user_id=actor_user_id,
                reason=reason,
                occurred_at=self.updated_at,
                auth_token_version=self.auth_token_version,
            )
        )

    def activate(
        self,
        now: datetime | None = None,
        *,
        actor_user_id: uuid.UUID | None = None,
        reason: object | None = None,
    ) -> None:
        if self.status is AccountStatus.ACTIVE:
            return
        # Explicit transition guard: only DEACTIVATED*/PENDING_VERIFICATION
        # accounts may be activated. SUSPENDED*/LOCKED* accounts must go
        # through restore()/unlock() (raising here prevents a suspension or
        # lock from being silently lifted with the wrong event semantics).
        AccountStatusPolicy.ensure_can_activate(
            status=self.status,
            is_verified=self.is_verified,
        )
        occurred_at = _now_or_system(now)
        object.__setattr__(
            self,
            "status",
            AccountStatusPolicy.next_status_after_activation(status=self.status),
        )
        self.updated_at = occurred_at
        self._record_event(
            UserActivated(
                user_id=self.id,
                actor_user_id=actor_user_id,
                reason=reason,
                occurred_at=self.updated_at,
                auth_token_version=self.auth_token_version,
            )
        )

    def suspend(
        self,
        reason: str,
        now: datetime | None = None,
        *,
        actor_user_id: uuid.UUID | None = None,
    ) -> None:
        if self.status in {
            AccountStatus.SUSPENDED,
            AccountStatus.SUSPENDED_PENDING_VERIFICATION,
        }:
            return
        occurred_at = _now_or_system(now)
        object.__setattr__(
            self,
            "status",
            AccountStatusPolicy.next_status_after_suspension(status=self.status),
        )
        self.rotate_auth_token_version(occurred_at)
        self._record_event(
            UserSuspended(
                user_id=self.id,
                reason=reason,
                actor_user_id=actor_user_id,
                occurred_at=self.updated_at,
                auth_token_version=self.auth_token_version,
            )
        )

    def restore(
        self,
        now: datetime | None = None,
        *,
        actor_user_id: uuid.UUID | None = None,
        reason: object | None = None,
    ) -> None:
        if self.status is AccountStatus.ACTIVE:
            return
        object.__setattr__(
            self,
            "status",
            AccountStatusPolicy.next_status_after_restore(
                status=self.status,
                is_verified=self.is_verified,
            ),
        )
        self.rotate_auth_token_version(now)
        self._record_event(
            UserRestored(
                user_id=self.id,
                actor_user_id=actor_user_id,
                reason=reason,
                occurred_at=self.updated_at,
                auth_token_version=self.auth_token_version,
            )
        )

    def lock(self, now: datetime | None = None) -> None:
        if self.status in {
            AccountStatus.LOCKED,
            AccountStatus.LOCKED_PENDING_VERIFICATION,
        }:
            return
        occurred_at = _now_or_system(now)
        object.__setattr__(
            self,
            "status",
            AccountStatusPolicy.next_status_after_lock(status=self.status),
        )
        self.rotate_auth_token_version(occurred_at)
        self._record_event(
            UserLocked(
                user_id=self.id,
                occurred_at=self.updated_at,
                auth_token_version=self.auth_token_version,
            )
        )

    def unlock(
        self,
        now: datetime | None = None,
        *,
        actor_user_id: uuid.UUID | None = None,
        reason: object | None = None,
    ) -> None:
        if self.status is AccountStatus.ACTIVE:
            return
        object.__setattr__(
            self,
            "status",
            AccountStatusPolicy.next_status_after_unlock(
                status=self.status,
                is_verified=self.is_verified,
            ),
        )
        self.rotate_auth_token_version(now)
        self._record_event(
            UserUnlocked(
                user_id=self.id,
                actor_user_id=actor_user_id,
                reason=reason,
                occurred_at=self.updated_at,
                auth_token_version=self.auth_token_version,
            )
        )

    def change_role(
        self,
        new_role: UserRole,
        *,
        actor_user_id: uuid.UUID | None = None,
        actor_role: UserRole | str | None = None,
        permissions=None,
        reason=None,
        now: datetime | None = None,
    ) -> None:
        new_role = UserRole(new_role)
        if new_role is self.role:
            return
        context = RoleAssignmentContext.for_actor(
            target_user_id=self.id,
            current_role=self.role,
            new_role=new_role,
            actor_user_id=actor_user_id,
            actor_role=actor_role,
            permissions=permissions,
        )
        self.role_assignment_policy.ensure_can_assign(context)

        previous_role = self.role
        object.__setattr__(self, "role", new_role)
        self.rotate_auth_token_version(now)
        self._record_event(
            UserRoleChanged(
                user_id=self.id,
                previous_role=previous_role,
                new_role=new_role,
                actor_user_id=actor_user_id,
                reason=reason,
                occurred_at=self.updated_at,
                auth_token_version=self.auth_token_version,
            )
        )

    def update_profile(
        self,
        *,
        first_name: str | None = None,
        last_name: str | None = None,
    ) -> None:
        next_first_name = self.first_name if first_name is None else first_name
        next_last_name = self.last_name if last_name is None else last_name
        name = PersonName(next_first_name, next_last_name)
        if name.first_name == self.first_name and name.last_name == self.last_name:
            return
        self.first_name = name.first_name
        self.last_name = name.last_name
        self.updated_at = _system_clock.now()

    def enable_two_factor(self, now: datetime | None = None) -> None:
        if not self.mfa_policy.can_enable_method(
            MfaMethod.TOTP,
            already_enabled=self.two_factor_enabled,
        ):
            return
        occurred_at = _now_or_system(now)
        object.__setattr__(self, "two_factor_enabled", True)
        self.rotate_auth_token_version(occurred_at)
        self._record_event(
            UserTwoFactorEnabled(
                user_id=self.id,
                occurred_at=self.updated_at,
                auth_token_version=self.auth_token_version,
            )
        )

    def disable_two_factor(self, now: datetime | None = None) -> None:
        if not self.mfa_policy.can_disable_method(
            MfaMethod.TOTP,
            enabled=self.two_factor_enabled,
        ):
            return
        occurred_at = _now_or_system(now)
        object.__setattr__(self, "two_factor_enabled", False)
        self.rotate_auth_token_version(occurred_at)
        self._record_event(
            UserTwoFactorDisabled(
                user_id=self.id,
                occurred_at=self.updated_at,
                auth_token_version=self.auth_token_version,
            )
        )

    def replace_two_factor(self, now: datetime | None = None) -> None:
        """Swap the enrolled TOTP authenticator for a new one.

        Two-factor stays enabled; only the authenticator secret changes (the
        caller persists the new secret). Replacement is a high-risk identity
        change: it rotates ``auth_token_version`` so every live session must
        re-authenticate, and it records ``UserTwoFactorReplaced`` so the
        account owner can be notified. Re-authentication (step-up) is enforced
        by the application layer before this mutator runs.
        """
        if not self.two_factor_enabled:
            return
        occurred_at = _now_or_system(now)
        self.rotate_auth_token_version(occurred_at)
        self._record_event(
            UserTwoFactorReplaced(
                user_id=self.id,
                occurred_at=self.updated_at,
                auth_token_version=self.auth_token_version,
            )
        )

    def link_oauth_provider(
        self, provider: object, now: datetime | None = None
    ) -> None:
        provider_value = getattr(provider, "value", provider)
        self._record_event(
            UserOAuthLinked(
                user_id=self.id,
                provider=str(provider_value),
                occurred_at=_now_or_system(now),
            )
        )

    def relink_oauth_provider(
        self, provider: object, now: datetime | None = None
    ) -> None:
        self.link_oauth_provider(provider, now=now)

    def record_login(self, now: datetime | None = None) -> None:
        occurred_at = _now_or_system(now)
        self.last_login = occurred_at
        self._record_event(
            UserLoggedIn(
                user_id=self.id,
                occurred_at=occurred_at,
                auth_token_version=self.auth_token_version,
            )
        )

    def account_status(self) -> AccountStatus:
        return self.status
