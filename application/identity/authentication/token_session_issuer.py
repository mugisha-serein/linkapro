"""Issue identity sessions, access/refresh token pairs, and MFA challenges.

The ``TokenSessionIssuer`` owns the *issuance* half of authentication: creating
the identity session, minting the access/refresh pair (optionally carrying the
``step_up`` claim), and — when a user's eligibility requires it — issuing an
MFA challenge with a single-use temp token. It has no opinion on *whether* a
login is allowed; that decision belongs to ``LoginEvaluator``.
"""

from application.identity.dtos import AuthenticationResult
from application.identity.shared.dtos import TokenClaims
from application.identity.shared.mappers import session_bootstrap_payload
from application.identity.shared.ports import MfaChallengeRepository, SessionRepository
from domain.identity.mfa import MfaChallengePolicy, MfaMethod
from domain.identity.sessions import TokenFamily
from domain.shared.utils import utc_now

from .authentication_status import AuthenticationStatus

AuthenticationDecision = AuthenticationResult


class TokenSessionIssuer:
    def __init__(
        self,
        token_service,
        session_store: SessionRepository,
        mfa_challenge_repository: MfaChallengeRepository | None = None,
        mfa_policy: MfaChallengePolicy | None = None,
    ):
        self.token_service = token_service
        self.session_store = session_store
        self.mfa_challenge_repository = mfa_challenge_repository
        self.mfa_policy = mfa_policy or MfaChallengePolicy()

    def issue_authenticated_login(
        self, user, *, step_up: bool = False
    ) -> AuthenticationDecision:
        """Mint a fresh authenticated session/token pair (no MFA involved)."""
        return self._issue_authenticated_tokens(user, step_up=step_up)

    def finalize_login(self, user, eligibility) -> AuthenticationDecision:
        """Complete an already-eligible login: MFA challenge or token pair.

        Called by ``LoginEvaluator`` once the account passes the eligibility
        policy. A user with MFA enabled gets a challenge + temp token; everyone
        else gets the authenticated token pair.
        """
        if eligibility.requires_mfa:
            if self.mfa_challenge_repository is None:
                raise ValueError("MFA challenge repository is required for MFA login")
            challenge = self.mfa_policy.issue_challenge(
                user_id=user.id,
                method=MfaMethod.TOTP,
                now=utc_now(),
            )
            self.mfa_challenge_repository.save(challenge)
            temp_token = self.token_service.create_temp_token(
                str(user.id), str(challenge.id)
            )
            if not temp_token:
                raise RuntimeError("MFA temp token generation failed")
            return AuthenticationDecision(
                status=AuthenticationStatus.MFA_REQUIRED,
                user=user,
                temp_token=temp_token,
            )
        return self._issue_authenticated_tokens(user)

    def _issue_authenticated_tokens(
        self, user, *, step_up: bool = False
    ) -> AuthenticationDecision:
        token_family = TokenFamily.issue()
        session_id = self.session_store.create_identity_session(
            user_id=str(user.id),
            token_family=token_family.id,
        )
        bootstrap_user = session_bootstrap_payload(user, session_id=session_id)
        token_claims = TokenClaims(
            user_id=str(user.id),
            role=user.role.value,
            family=token_family.id,
            session_id=session_id,
            auth_token_version=getattr(user, "auth_token_version", 0),
        )
        access_token = self.token_service.create_access_token(
            token_claims.user_id,
            token_claims.role or "",
            family_id=token_claims.family,
            bootstrap_claims=bootstrap_user,
            auth_token_version=token_claims.auth_token_version,
            step_up=step_up,
        )
        refresh_token = self.token_service.create_refresh_token(
            token_claims.user_id,
            token_claims.role,
            family_id=token_claims.family,
            bootstrap_claims=bootstrap_user,
            auth_token_version=token_claims.auth_token_version,
        )
        return AuthenticationDecision(
            status=AuthenticationStatus.AUTHENTICATED,
            user=user,
            access_token=access_token,
            refresh_token=refresh_token,
            bootstrap_user=bootstrap_user,
        )


__all__ = ["AuthenticationDecision", "TokenSessionIssuer"]
