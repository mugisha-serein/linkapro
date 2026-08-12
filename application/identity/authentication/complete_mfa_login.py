"""Complete a password login that requires MFA."""

from application.identity.authentication.complete_mfa_login_command import (
    LoginTwoFactorCommand,
)
from application.identity.mfa.consume_recovery_code import (
    ConsumeRecoveryCodeCommand,
    ConsumeRecoveryCodeUseCase,
)
from application.identity.shared.ports import (
    AccountRepository,
    EventOutbox,
    MfaChallengeRepository,
    MfaReplayStore,
    TokenRevocationStore,
    TotpSecretRepository,
    TotpService,
)
from domain.identity.authentication import evaluate_authentication_eligibility
from domain.identity.mfa import MfaChallengeExpired, MfaChallengePolicy
from domain.shared.utils import utc_now

from .authenticated_session_issuer import (
    AuthenticatedSessionIssuer,
    AuthenticationDecision,
    AuthenticationStatus,
)


class CompleteMfaLoginUseCase:
    def __init__(
        self,
        *,
        account_repository: AccountRepository,
        totp_secret_repository: TotpSecretRepository,
        token_service,
        token_blacklist: TokenRevocationStore,
        mfa_challenge_repository: MfaChallengeRepository,
        mfa_replay_store: MfaReplayStore,
        totp_service: TotpService,
        consume_recovery_code_use_case: ConsumeRecoveryCodeUseCase,
        event_outbox: EventOutbox,
        session_issuer: AuthenticatedSessionIssuer,
        mfa_policy: MfaChallengePolicy | None = None,
    ) -> None:
        self.account_repository = account_repository
        self.totp_secret_repository = totp_secret_repository
        self.token_service = token_service
        self.token_blacklist = token_blacklist
        self.mfa_challenge_repository = mfa_challenge_repository
        self.mfa_replay_store = mfa_replay_store
        self.totp_service = totp_service
        self.consume_recovery_code_use_case = consume_recovery_code_use_case
        self.session_issuer = session_issuer
        self.event_outbox = event_outbox
        self.mfa_policy = mfa_policy or MfaChallengePolicy()

    def execute(self, cmd: LoginTwoFactorCommand) -> AuthenticationDecision:
        grant = self.token_service.inspect_mfa_login_grant(cmd.temp_token)
        if not grant:
            return AuthenticationDecision(
                status=AuthenticationStatus.INVALID_TEMP_TOKEN
            )

        if self.token_blacklist.is_mfa_grant_blacklisted(grant):
            return AuthenticationDecision(
                status=AuthenticationStatus.INVALID_TEMP_TOKEN
            )

        user = self.account_repository.get_by_id(grant.account_id)
        if not user:
            return AuthenticationDecision(
                status=AuthenticationStatus.INVALID_TEMP_TOKEN
            )
        # The account may have been restricted between the MFA challenge being
        # issued and this code submission; re-check eligibility through the
        # same policy as the login step (single source of truth).
        rejection = self.session_issuer.rejection_decision(
            user,
            evaluate_authentication_eligibility(user),
        )
        if rejection is not None:
            return rejection

        secret = self.totp_secret_repository.get_totp_secret(user.id)
        if not secret:
            return AuthenticationDecision(
                status=AuthenticationStatus.INVALID_TEMP_TOKEN
            )

        challenge = self.mfa_challenge_repository.get(grant.challenge_id)
        if challenge is None or challenge.user_id != user.id:
            return AuthenticationDecision(
                status=AuthenticationStatus.INVALID_TEMP_TOKEN
            )

        now = utc_now()
        totp_accepted = self.totp_service.verify(secret, cmd.token, now=now)
        recovery_accepted = False
        if not totp_accepted and _challenge_can_attempt(challenge, now=now):
            recovery_accepted = self.consume_recovery_code_use_case.execute(
                ConsumeRecoveryCodeCommand(user_id=user.id, code=cmd.token)
            )
        result = self.mfa_policy.verify_challenge(
            challenge=challenge,
            accepted=totp_accepted or recovery_accepted,
            now=now,
        )
        if not result.accepted:
            self.mfa_challenge_repository.save(result.challenge)
            return AuthenticationDecision(status=AuthenticationStatus.INVALID_MFA_CODE)
        if totp_accepted and self.mfa_replay_store.has_been_used(
            challenge.id, cmd.token
        ):
            return AuthenticationDecision(status=AuthenticationStatus.INVALID_MFA_CODE)
        if totp_accepted:
            self.mfa_replay_store.mark_used(
                challenge.id,
                cmd.token,
                ttl=self.mfa_policy.remaining_challenge_ttl_seconds(challenge, now=now),
            )
        self.mfa_challenge_repository.save(result.challenge)

        user.record_login()
        self.account_repository.save(user)
        for event in user.pull_events():
            self.event_outbox.dispatch(event)

        # A fresh TOTP code proves possession of the authenticator secret right
        # now, which is a strong step-up signal: the access token carries the
        # step_up claim so the user can immediately manage MFA and recovery
        # codes without a second password prompt. A recovery code is a static,
        # long-lived secret and must NOT confer step-up the way a live TOTP
        # code does — an attacker holding a leaked recovery code would
        # otherwise be able to disable MFA / regenerate codes outright. So a
        # recovery-code login gets a plain access token and the user must
        # re-authenticate with their password (step-up) before MFA management.
        # The refresh token stays non-step-up either way so the grant does not
        # propagate through rotation.
        decision = self.session_issuer.issue_authenticated_login(
            user, step_up=not recovery_accepted
        )
        self.token_blacklist.blacklist_mfa_grant(grant)
        return decision


__all__ = ["CompleteMfaLoginUseCase"]


def _challenge_can_attempt(challenge, *, now) -> bool:
    try:
        return challenge.can_attempt(now=now)
    except MfaChallengeExpired:
        return False
