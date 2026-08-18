"""Authenticate an account with email and password."""

from datetime import UTC, datetime

from application.identity.account_lockout import AccountLockoutService
from application.identity.authentication.login_with_password_command import (
    LoginUserCommand,
)
from application.identity.shared.ports import (
    AccountRepository,
    EventOutbox,
    PasswordHasher,
    SecurityEventRepository,
)
from domain.identity.security import SecurityEvent, SecurityEventType

from .authenticated_session_issuer import (
    AuthenticatedSessionIssuer,
    AuthenticationDecision,
    AuthenticationStatus,
)


class LoginWithPasswordUseCase:
    def __init__(
        self,
        *,
        account_repository: AccountRepository,
        password_hasher: PasswordHasher,
        event_outbox: EventOutbox,
        account_lockout_service: AccountLockoutService,
        session_issuer: AuthenticatedSessionIssuer,
        # Audit trail for outcomes the domain model cannot express (failed
        # attempts and lockout). Successful logins are recorded by the
        # SecurityEventRecordingDispatcher from the UserLoggedIn domain event
        # fired on success, so this use case never records LOGIN_SUCCEEDED
        # itself. Optional for backward compatibility; the composition root
        # always provides it.
        security_event_repository: SecurityEventRepository | None = None,
    ) -> None:
        self.account_repository = account_repository
        self.password_hasher = password_hasher
        self.session_issuer = session_issuer
        self.event_outbox = event_outbox
        self.account_lockout_service = account_lockout_service
        self.security_event_repository = security_event_repository

    def execute(self, cmd: LoginUserCommand) -> AuthenticationDecision:
        account_key = str(cmd.email)
        if self.account_lockout_service.is_locked(account_key).locked:
            return AuthenticationDecision(AuthenticationStatus.LOCKED)

        user = self.account_repository.get_by_email(cmd.email)
        if not user:
            self.password_hasher.verify_against_dummy(cmd.plain_password)
            return self._record_invalid_credentials(
                account_key,
                status=AuthenticationStatus.USER_NOT_FOUND,
                cmd=cmd,
            )

        # No role-shape guard here: the repository/rehydrator contract is that
        # every user it returns carries a valid role, so a shapeless user is a
        # persistence failure, not a login outcome.
        decision = self.session_issuer.evaluate_password_login(
            user=user,
            plain_password=cmd.plain_password,
            password_hasher=self.password_hasher,
        )
        if decision.status in {
            AuthenticationStatus.INVALID_CREDENTIALS,
            AuthenticationStatus.PASSWORD_MISMATCH,
        }:
            return self._record_invalid_credentials(
                account_key, user=user, status=decision.status, cmd=cmd
            )
        if decision.status is AuthenticationStatus.MFA_REQUIRED:
            self.account_lockout_service.record_success(account_key)
            return decision
        if decision.status is not AuthenticationStatus.AUTHENTICATED:
            return decision

        self.account_lockout_service.record_success(account_key)
        user.record_login()
        self.account_repository.save(user)
        for event in user.pull_events():
            self.event_outbox.dispatch(event)

        return decision

    def _record_invalid_credentials(
        self,
        account_key: str,
        *,
        user=None,
        status: AuthenticationStatus = AuthenticationStatus.INVALID_CREDENTIALS,
        cmd: LoginUserCommand | None = None,
    ) -> AuthenticationDecision:
        decision = self.account_lockout_service.record_failure(account_key)
        if decision.locked:
            self._record_security_event(
                user, SecurityEventType.LOGIN_LOCKED, cmd=cmd
            )
            return AuthenticationDecision(AuthenticationStatus.LOCKED, user=user)
        self._record_security_event(user, SecurityEventType.LOGIN_FAILED, cmd=cmd)
        return AuthenticationDecision(status, user=user)

    def _record_security_event(
        self,
        user,
        event_type: SecurityEventType,
        *,
        cmd: LoginUserCommand | None,
    ) -> None:
        # Unknown-account failures carry no user id; they remain visible via
        # the AuthenticationAttempt records and throttles instead.
        if user is None or self.security_event_repository is None:
            return
        self.security_event_repository.append(
            SecurityEvent(
                user_id=user.id,
                event_type=event_type,
                occurred_at=datetime.now(UTC),
                ip_address=cmd.ip_address if cmd else None,
                user_agent=cmd.user_agent if cmd else None,
                device_label=cmd.device_label if cmd else None,
            )
        )


__all__ = ["LoginWithPasswordUseCase"]
