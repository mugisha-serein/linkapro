"""Composition facade over the login evaluator and the token/session issuer.

T1: the old ``AuthenticatedSessionIssuer`` god collaborator (password
evaluation + OAuth evaluation + rejection mapping + MFA challenge issuance +
token/session issuance) is split into two focused collaborators:

- ``LoginEvaluator`` — decides *whether* an account may authenticate
  (password/OAuth/rejection) and delegates issuance.
- ``TokenSessionIssuer`` — *issues* the MFA challenge or the authenticated
  session/token pair once a login is allowed.

This module keeps the historical public name and constructor so existing
wiring (``services.py``, ``GoogleLoginUseCase``) and tests keep working
unchanged; all real logic lives in the collaborators.
"""

from application.identity.dtos import AuthenticationResult
from application.identity.shared.ports import (
    MfaChallengeRepository,
    PasswordHasher,
    SessionRepository,
)
from domain.identity.mfa import MfaChallengePolicy

from .authentication_status import AuthenticationStatus
from .login_evaluator import LoginEvaluator
from .token_session_issuer import TokenSessionIssuer

AuthenticationDecision = AuthenticationResult


class AuthenticatedSessionIssuer:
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
        # Kept for parity with the pre-split surface; the token/session issuer
        # is the actual consumer of the policy.
        self.mfa_policy = mfa_policy or MfaChallengePolicy()
        self.token_session_issuer = TokenSessionIssuer(
            token_service,
            session_store,
            mfa_challenge_repository=mfa_challenge_repository,
            mfa_policy=self.mfa_policy,
        )
        self.login_evaluator = LoginEvaluator(self.token_session_issuer)

    def evaluate_password_login(
        self,
        user,
        plain_password,
        password_hasher: PasswordHasher,
    ) -> AuthenticationDecision:
        return self.login_evaluator.evaluate_password_login(
            user,
            plain_password,
            password_hasher,
        )

    def evaluate_oauth_login(self, user) -> AuthenticationDecision:
        return self.login_evaluator.evaluate_oauth_login(user)

    @staticmethod
    def rejection_decision(user, eligibility) -> AuthenticationDecision | None:
        return LoginEvaluator.rejection_decision(user, eligibility)

    def issue_authenticated_login(
        self, user, *, step_up: bool = False
    ) -> AuthenticationDecision:
        return self.token_session_issuer.issue_authenticated_login(
            user, step_up=step_up
        )


__all__ = [
    "AuthenticatedSessionIssuer",
    "AuthenticationDecision",
    "AuthenticationStatus",
]
