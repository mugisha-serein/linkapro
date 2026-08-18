from django.conf import settings

from application.identity.account import (
    ChangeEmailUseCase,
    DeactivateAccountUseCase,
    RegisterAccountUseCase,
    UpdateAccountProfileUseCase,
)
from application.identity.account_lockout import (
    AccountLockoutConfig,
    AccountLockoutService,
)
from application.identity.authentication import (
    AuthenticatedSessionIssuer,
    CompleteMfaLoginUseCase,
    LoginWithPasswordUseCase,
)
from application.identity.authorization import (
    AssignRoleUseCase,
    ReactivateAccountUseCase,
    RestoreAccountUseCase,
    SuspendAccountUseCase,
    UnlockAccountUseCase,
)
from application.identity.credentials import ChangePasswordUseCase, SetupPasswordUseCase
from application.identity.mfa import (
    BeginMfaEnrollmentUseCase,
    ConfirmMfaEnrollmentUseCase,
    ConsumeRecoveryCodeUseCase,
    DisableMfaUseCase,
    GenerateRecoveryCodesUseCase,
    RegenerateRecoveryCodesUseCase,
)
from application.identity.oauth import ConfirmOAuthLinkUseCase, GoogleLoginUseCase
from application.identity.queries import GetAccountQueryUseCase
from application.identity.recovery import RequestPasswordResetUseCase
from application.identity.recovery.reset_password import ResetPasswordCommandHandler
from application.identity.shared.security_event_recording import (
    SecurityEventRecordingDispatcher,
)
from application.identity.sessions import (
    ListActiveSessionsUseCase,
    RefreshSessionUseCase,
    RevokeAllSessionsUseCase,
    RevokeCurrentSessionUseCase,
    RevokeOtherSessionsUseCase,
    RevokeSessionUseCase,
    StepUpAccessUseCase,
)
from application.identity.verification import (
    RequestEmailVerificationByEmailUseCase,
    RequestEmailVerificationUseCase,
    ResendEmailVerificationUseCase,
    VerifyEmailUseCase,
)
from infrastructure.identity.clock import SystemClock
from infrastructure.identity.django_authentication_attempt_repository import (
    DjangoAuthenticationAttemptRepository,
)
from infrastructure.identity.django_identity_event_outbox import (
    DjangoIdentityEventOutboxDispatcher,
)
from infrastructure.identity.django_identity_session_store import (
    DjangoIdentitySessionStore,
)
from infrastructure.identity.django_mfa_challenge_store import (
    DjangoMfaChallengeRepository,
    DjangoMfaEnrollmentStore,
    DjangoMfaReplayStore,
)
from infrastructure.identity.django_mfa_recovery_codes import (
    DjangoMfaRecoveryCodeRepository,
    HmacRecoveryCodeHasher,
    SecureRecoveryCodeGenerator,
)
from infrastructure.identity.django_oauth_token_repository import (
    DjangoOAuthTokenRepository,
)
from infrastructure.identity.django_password_reset_gateway import (
    DjangoPasswordResetGateway,
)
from infrastructure.identity.django_pending_oauth_link_store import (
    DjangoPendingOAuthLinkStore,
)
from infrastructure.identity.django_security_event_repository import (
    DjangoSecurityEventRepository,
)
from infrastructure.identity.django_unit_of_work import DjangoIdentityUnitOfWork
from infrastructure.identity.django_user_repository import DjangoUserRepository
from infrastructure.identity.django_verification_challenge_repository import (
    DjangoVerificationChallengeRepository,
    verification_code_hmac_key,
)
from infrastructure.identity.email_verification_sender import (
    DjangoEmailVerificationSender,
)
from infrastructure.identity.google_oauth_adapter import GoogleOAuthAdapter
from infrastructure.identity.id_generator import UuidGenerator
from infrastructure.identity.jwt_token_service import JWTTokenService
from infrastructure.identity.pyotp_totp_service import PyotpTotpService
from infrastructure.identity.shared.security_primitives import (
    DjangoPasswordHasher,
    RedisTokenBlacklist,
)
from interface.identity.password_reset_request_gateway import (
    DjangoPasswordResetRequestGateway,
)


class IdentityCommandFacade:
    def __init__(
        self,
        *,
        register_account_use_case,
        update_account_profile_use_case,
        deactivate_account_use_case,
        login_with_password_use_case,
        complete_mfa_login_use_case,
        begin_mfa_enrollment_use_case,
        confirm_mfa_enrollment_use_case,
        disable_mfa_use_case,
        verify_email_use_case,
        assign_role_use_case,
        suspend_account_use_case,
        restore_account_use_case,
        reactivate_account_use_case,
        unlock_account_use_case,
    ) -> None:
        self.register_account_use_case = register_account_use_case
        self.update_account_profile_use_case = update_account_profile_use_case
        self.deactivate_account_use_case = deactivate_account_use_case
        self.login_with_password_use_case = login_with_password_use_case
        self.complete_mfa_login_use_case = complete_mfa_login_use_case
        self.begin_mfa_enrollment_use_case = begin_mfa_enrollment_use_case
        self.confirm_mfa_enrollment_use_case = confirm_mfa_enrollment_use_case
        self.disable_mfa_use_case = disable_mfa_use_case
        self.verify_email_use_case = verify_email_use_case
        self.assign_role_use_case = assign_role_use_case
        self.suspend_account_use_case = suspend_account_use_case
        self.restore_account_use_case = restore_account_use_case
        self.reactivate_account_use_case = reactivate_account_use_case
        self.unlock_account_use_case = unlock_account_use_case

    def register_user(self, cmd):
        return self.register_account_use_case.execute(cmd)

    def login_user(self, cmd):
        return self.login_with_password_use_case.execute(cmd)

    def verify_email(self, cmd) -> None:
        self.verify_email_use_case.execute(cmd)

    def update_profile(self, cmd):
        return self.update_account_profile_use_case.execute(cmd)

    def deactivate_user(self, cmd) -> None:
        self.deactivate_account_use_case.execute(cmd)

    def enable_two_factor(self, cmd):
        return self.begin_mfa_enrollment_use_case.execute(cmd)

    def verify_two_factor_setup(self, cmd) -> None:
        self.confirm_mfa_enrollment_use_case.execute(cmd)

    def disable_mfa(self, cmd) -> None:
        self.disable_mfa_use_case.execute(cmd)

    def login_two_factor(self, cmd):
        return self.complete_mfa_login_use_case.execute(cmd)

    def assign_role(self, cmd) -> None:
        self.assign_role_use_case.execute(cmd)

    def suspend_account(self, cmd) -> None:
        self.suspend_account_use_case.execute(cmd)

    def restore_account(self, cmd) -> None:
        self.restore_account_use_case.execute(cmd)

    def reactivate_account(self, cmd) -> None:
        self.reactivate_account_use_case.execute(cmd)

    def unlock_account(self, cmd) -> None:
        self.unlock_account_use_case.execute(cmd)


def get_command_handlers():
    # Single construction site: every use case is built by its own factory, so
    # the facade is a pure composition — there is no second place where a use
    # case can be wired differently from the views.
    return IdentityCommandFacade(
        register_account_use_case=get_register_account_use_case(),
        update_account_profile_use_case=get_update_account_profile_use_case(),
        deactivate_account_use_case=get_deactivate_account_use_case(),
        login_with_password_use_case=get_login_with_password_use_case(),
        complete_mfa_login_use_case=get_complete_mfa_login_use_case(),
        begin_mfa_enrollment_use_case=get_begin_mfa_enrollment_use_case(),
        confirm_mfa_enrollment_use_case=get_confirm_mfa_enrollment_use_case(),
        disable_mfa_use_case=get_disable_mfa_use_case(),
        verify_email_use_case=get_verify_email_use_case(),
        assign_role_use_case=get_assign_role_use_case(),
        suspend_account_use_case=get_suspend_account_use_case(),
        restore_account_use_case=get_restore_account_use_case(),
        reactivate_account_use_case=get_reactivate_account_use_case(),
        unlock_account_use_case=get_unlock_account_use_case(),
    )


def _login_lockout_config() -> AccountLockoutConfig:
    lockout_seconds = int(getattr(settings, "LOGIN_FAILURE_LOCKOUT_SECONDS", 900))
    return AccountLockoutConfig(
        max_failures=int(getattr(settings, "LOGIN_FAILURE_LOCKOUT_THRESHOLD", 8)),
        observation_window_seconds=int(
            getattr(
                settings, "LOGIN_FAILURE_OBSERVATION_WINDOW_SECONDS", lockout_seconds
            )
        ),
        lock_duration_seconds=lockout_seconds,
    )


def _account_lockout_service() -> AccountLockoutService:
    return AccountLockoutService(
        repository=DjangoAuthenticationAttemptRepository(),
        config=_login_lockout_config(),
    )


def _security_event_repository() -> DjangoSecurityEventRepository:
    return DjangoSecurityEventRepository()


def _event_outbox():
    """Durable domain-event outbox wrapped with SecurityEvent audit recording.

    Every use case dispatches its domain events through this helper, so
    security-relevant events (password/email changes, MFA lifecycle, session
    revocation, role/account changes, logins) are appended to the audit trail
    at the same transaction as the aggregate write.
    """
    return SecurityEventRecordingDispatcher(
        DjangoIdentityEventOutboxDispatcher(),
        _security_event_repository(),
    )


def _session_issuer() -> AuthenticatedSessionIssuer:
    return AuthenticatedSessionIssuer(
        JWTTokenService(),
        DjangoIdentitySessionStore(),
        mfa_challenge_repository=DjangoMfaChallengeRepository(),
    )


def get_register_account_use_case() -> RegisterAccountUseCase:
    return RegisterAccountUseCase(
        account_repository=DjangoUserRepository(),
        password_hasher=DjangoPasswordHasher(),
        event_outbox=_event_outbox(),
        clock=SystemClock(),
        id_generator=UuidGenerator(),
        unit_of_work=DjangoIdentityUnitOfWork(),
    )


def get_update_account_profile_use_case() -> UpdateAccountProfileUseCase:
    return UpdateAccountProfileUseCase(
        account_repository=DjangoUserRepository(),
    )


def get_change_email_use_case() -> ChangeEmailUseCase:
    return ChangeEmailUseCase(
        account_repository=DjangoUserRepository(),
        password_hasher=DjangoPasswordHasher(),
        verification_challenge_repository=DjangoVerificationChallengeRepository(),
        token_service=JWTTokenService(),
        email_verification_sender=DjangoEmailVerificationSender(),
        event_outbox=_event_outbox(),
        unit_of_work=DjangoIdentityUnitOfWork(),
        # Same server-side pepper as the issuance/verification flows.
        code_hmac_key=verification_code_hmac_key(),
    )


def get_deactivate_account_use_case() -> DeactivateAccountUseCase:
    return DeactivateAccountUseCase(
        account_repository=DjangoUserRepository(),
        event_outbox=_event_outbox(),
        clock=SystemClock(),
        unit_of_work=DjangoIdentityUnitOfWork(),
        revoke_all_sessions_use_case=get_revoke_all_sessions_use_case(),
    )


def get_login_with_password_use_case() -> LoginWithPasswordUseCase:
    return LoginWithPasswordUseCase(
        account_repository=DjangoUserRepository(),
        password_hasher=DjangoPasswordHasher(),
        event_outbox=_event_outbox(),
        account_lockout_service=_account_lockout_service(),
        session_issuer=_session_issuer(),
        security_event_repository=_security_event_repository(),
    )


def get_complete_mfa_login_use_case() -> CompleteMfaLoginUseCase:
    recovery_code_repository = DjangoMfaRecoveryCodeRepository()
    return CompleteMfaLoginUseCase(
        account_repository=DjangoUserRepository(),
        totp_secret_repository=DjangoUserRepository(),
        token_service=JWTTokenService(),
        token_blacklist=RedisTokenBlacklist(),
        mfa_challenge_repository=DjangoMfaChallengeRepository(),
        mfa_replay_store=DjangoMfaReplayStore(),
        totp_service=PyotpTotpService(),
        consume_recovery_code_use_case=ConsumeRecoveryCodeUseCase(
            recovery_code_repository=recovery_code_repository,
            recovery_code_hasher=HmacRecoveryCodeHasher(),
            clock=SystemClock(),
        ),
        event_outbox=_event_outbox(),
        session_issuer=_session_issuer(),
    )


def get_begin_mfa_enrollment_use_case() -> BeginMfaEnrollmentUseCase:
    return BeginMfaEnrollmentUseCase(
        account_repository=DjangoUserRepository(),
        mfa_enrollment_repository=DjangoMfaEnrollmentStore(),
        totp_service=PyotpTotpService(),
    )


def get_confirm_mfa_enrollment_use_case() -> ConfirmMfaEnrollmentUseCase:
    return ConfirmMfaEnrollmentUseCase(
        account_repository=DjangoUserRepository(),
        totp_secret_repository=DjangoUserRepository(),
        mfa_enrollment_repository=DjangoMfaEnrollmentStore(),
        mfa_replay_store=DjangoMfaReplayStore(),
        totp_service=PyotpTotpService(),
        event_outbox=_event_outbox(),
        unit_of_work=DjangoIdentityUnitOfWork(),
    )


def get_verify_email_use_case() -> VerifyEmailUseCase:
    return VerifyEmailUseCase(
        account_repository=DjangoUserRepository(),
        verification_challenge_repository=DjangoVerificationChallengeRepository(),
        token_service=JWTTokenService(),
        event_outbox=_event_outbox(),
        # Same server-side pepper the issuance flow hashes codes with — a
        # keyless verify policy would be a mismatch (fail-closed only when
        # codes are checked, silent inconsistency otherwise).
        code_hmac_key=verification_code_hmac_key(),
    )


def get_query_handlers():
    return GetAccountQueryUseCase(
        account_repository=DjangoUserRepository(),
    )


def get_google_oauth_adapter() -> GoogleOAuthAdapter:
    return GoogleOAuthAdapter()


def get_google_login_use_case() -> GoogleLoginUseCase:
    return GoogleLoginUseCase(
        user_repo=DjangoUserRepository(),
        oauth_repo=DjangoOAuthTokenRepository(),
        token_service=JWTTokenService(),
        session_store=DjangoIdentitySessionStore(),
        clock=SystemClock(),
        id_generator=UuidGenerator(),
        mfa_challenge_repository=DjangoMfaChallengeRepository(),
        event_dispatcher=_event_outbox(),
        unit_of_work=DjangoIdentityUnitOfWork(),
    )


def get_pending_oauth_link_store() -> DjangoPendingOAuthLinkStore:
    return DjangoPendingOAuthLinkStore()


def get_confirm_oauth_link_use_case() -> ConfirmOAuthLinkUseCase:
    return ConfirmOAuthLinkUseCase(
        pending_link_store=get_pending_oauth_link_store(),
        google_login_use_case=get_google_login_use_case(),
        account_repository=DjangoUserRepository(),
        password_hasher=DjangoPasswordHasher(),
        clock=SystemClock(),
    )


def get_refresh_session_use_case() -> RefreshSessionUseCase:
    session_store = DjangoIdentitySessionStore()
    return RefreshSessionUseCase(
        blacklist=RedisTokenBlacklist(),
        session_repository=session_store,
        session_security_state_reader=session_store,
        session_bootstrap_reader=session_store,
        token_service=JWTTokenService(),
    )


def get_revoke_session_use_case() -> RevokeCurrentSessionUseCase:
    return RevokeCurrentSessionUseCase(
        blacklist=RedisTokenBlacklist(),
        session_repository=DjangoIdentitySessionStore(),
        token_service=JWTTokenService(),
    )


def get_step_up_access_use_case() -> StepUpAccessUseCase:
    return StepUpAccessUseCase(
        account_repository=DjangoUserRepository(),
        password_hasher=DjangoPasswordHasher(),
        token_service=JWTTokenService(),
    )


def get_reset_password_handler() -> ResetPasswordCommandHandler:
    reset_gateway = DjangoPasswordResetGateway()
    return ResetPasswordCommandHandler(
        account_repository=DjangoUserRepository(),
        password_reset_repository=reset_gateway,
        password_history_repository=reset_gateway,
        password_hasher=DjangoPasswordHasher(),
        event_outbox=_event_outbox(),
        revoke_all_sessions_use_case=get_revoke_all_sessions_use_case(),
        unit_of_work=DjangoIdentityUnitOfWork(),
    )


def get_request_password_reset_use_case() -> RequestPasswordResetUseCase:
    # The use case owns the request-time decision (does an active account
    # exist for this email?) through the repository; the gateway only delivers.
    return RequestPasswordResetUseCase(
        account_repository=DjangoUserRepository(),
        gateway=DjangoPasswordResetRequestGateway(),
    )


def get_request_email_verification_use_case() -> RequestEmailVerificationUseCase:
    return RequestEmailVerificationUseCase(
        account_repository=DjangoUserRepository(),
        verification_challenge_repository=DjangoVerificationChallengeRepository(),
        token_service=JWTTokenService(),
        email_verification_sender=DjangoEmailVerificationSender(),
        event_outbox=_event_outbox(),
        code_hmac_key=verification_code_hmac_key(),
    )


def get_request_email_verification_by_email_use_case() -> (
    RequestEmailVerificationByEmailUseCase
):
    return RequestEmailVerificationByEmailUseCase(
        account_repository=DjangoUserRepository(),
        request_verification=get_request_email_verification_use_case(),
    )


def get_resend_email_verification_use_case() -> ResendEmailVerificationUseCase:
    return ResendEmailVerificationUseCase(
        account_repository=DjangoUserRepository(),
        verification_challenge_repository=DjangoVerificationChallengeRepository(),
        token_service=JWTTokenService(),
        email_verification_sender=DjangoEmailVerificationSender(),
        event_outbox=_event_outbox(),
    )


def get_setup_password_use_case() -> SetupPasswordUseCase:
    return SetupPasswordUseCase(
        account_repository=DjangoUserRepository(),
        password_hasher=DjangoPasswordHasher(),
        event_outbox=_event_outbox(),
        revoke_all_sessions_use_case=get_revoke_all_sessions_use_case(),
        unit_of_work=DjangoIdentityUnitOfWork(),
    )


def get_change_password_use_case() -> ChangePasswordUseCase:
    return ChangePasswordUseCase(
        account_repository=DjangoUserRepository(),
        password_hasher=DjangoPasswordHasher(),
        event_outbox=_event_outbox(),
        revoke_all_sessions_use_case=get_revoke_all_sessions_use_case(),
        unit_of_work=DjangoIdentityUnitOfWork(),
    )


def get_generate_recovery_codes_use_case() -> GenerateRecoveryCodesUseCase:
    return GenerateRecoveryCodesUseCase(
        account_repository=DjangoUserRepository(),
        recovery_code_repository=DjangoMfaRecoveryCodeRepository(),
        recovery_code_generator=SecureRecoveryCodeGenerator(),
        recovery_code_hasher=HmacRecoveryCodeHasher(),
        id_generator=UuidGenerator(),
        unit_of_work=DjangoIdentityUnitOfWork(),
    )


def get_regenerate_recovery_codes_use_case() -> RegenerateRecoveryCodesUseCase:
    recovery_code_repository = DjangoMfaRecoveryCodeRepository()
    return RegenerateRecoveryCodesUseCase(
        account_repository=DjangoUserRepository(),
        generate_recovery_codes_use_case=GenerateRecoveryCodesUseCase(
            account_repository=DjangoUserRepository(),
            recovery_code_repository=recovery_code_repository,
            recovery_code_generator=SecureRecoveryCodeGenerator(),
            recovery_code_hasher=HmacRecoveryCodeHasher(),
            id_generator=UuidGenerator(),
            unit_of_work=DjangoIdentityUnitOfWork(),
        ),
        unit_of_work=DjangoIdentityUnitOfWork(),
    )


def get_disable_mfa_use_case() -> DisableMfaUseCase:
    return DisableMfaUseCase(
        account_repository=DjangoUserRepository(),
        totp_secret_repository=DjangoUserRepository(),
        event_outbox=_event_outbox(),
        clock=SystemClock(),
        unit_of_work=DjangoIdentityUnitOfWork(),
    )


def get_revoke_all_sessions_use_case() -> RevokeAllSessionsUseCase:
    return RevokeAllSessionsUseCase(
        session_repository=DjangoIdentitySessionStore(),
        token_family_repository=RedisTokenBlacklist(),
    )


def get_list_active_sessions_use_case() -> ListActiveSessionsUseCase:
    return ListActiveSessionsUseCase(
        session_repository=DjangoIdentitySessionStore(),
    )


def get_revoke_named_session_use_case() -> RevokeSessionUseCase:
    return RevokeSessionUseCase(
        session_repository=DjangoIdentitySessionStore(),
        token_family_repository=RedisTokenBlacklist(),
    )


def get_revoke_other_sessions_use_case() -> RevokeOtherSessionsUseCase:
    return RevokeOtherSessionsUseCase(
        session_repository=DjangoIdentitySessionStore(),
        token_family_repository=RedisTokenBlacklist(),
    )


def get_assign_role_use_case() -> AssignRoleUseCase:
    return AssignRoleUseCase(
        account_repository=DjangoUserRepository(),
        event_outbox=_event_outbox(),
        clock=SystemClock(),
        unit_of_work=DjangoIdentityUnitOfWork(),
    )


def get_suspend_account_use_case() -> SuspendAccountUseCase:
    return SuspendAccountUseCase(
        account_repository=DjangoUserRepository(),
        event_outbox=_event_outbox(),
        clock=SystemClock(),
        unit_of_work=DjangoIdentityUnitOfWork(),
        revoke_all_sessions_use_case=get_revoke_all_sessions_use_case(),
    )


def get_reactivate_account_use_case() -> ReactivateAccountUseCase:
    return ReactivateAccountUseCase(
        account_repository=DjangoUserRepository(),
        event_outbox=_event_outbox(),
        clock=SystemClock(),
        unit_of_work=DjangoIdentityUnitOfWork(),
    )


def get_unlock_account_use_case() -> UnlockAccountUseCase:
    return UnlockAccountUseCase(
        account_repository=DjangoUserRepository(),
        event_outbox=_event_outbox(),
        clock=SystemClock(),
        unit_of_work=DjangoIdentityUnitOfWork(),
    )


def get_restore_account_use_case() -> RestoreAccountUseCase:
    return RestoreAccountUseCase(
        account_repository=DjangoUserRepository(),
        event_outbox=_event_outbox(),
        clock=SystemClock(),
        unit_of_work=DjangoIdentityUnitOfWork(),
    )
