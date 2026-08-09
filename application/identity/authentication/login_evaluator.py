"""Evaluate whether an account may authenticate.

``LoginEvaluator`` owns the *decision* half of authentication: it consults the
domain eligibility policy (the single source of truth for *whether* an account
may authenticate), maps a denial onto the wire-level status (``LOCKED`` vs
``INACTIVE``), verifies the presented password when one exists, and — once the
login is allowed — delegates issuance (MFA challenge or token pair) to the
``TokenSessionIssuer`` collaborator.
"""
from application.identity.dtos import AuthenticationResult
from application.identity.shared.ports import PasswordHasher
from domain.identity.authentication import REASON_LOCKED, evaluate_authentication_eligibility

from .authentication_status import AuthenticationStatus
from .token_session_issuer import TokenSessionIssuer


AuthenticationDecision = AuthenticationResult


class LoginEvaluator:
    def __init__(self, token_session_issuer: TokenSessionIssuer) -> None:
        self.token_session_issuer = token_session_issuer

    def evaluate_password_login(
        self,
        user,
        plain_password,
        password_hasher: PasswordHasher,
    ) -> AuthenticationDecision:
        eligibility = evaluate_authentication_eligibility(user)
        rejection = self.rejection_decision(user, eligibility)
        if rejection is not None:
            return rejection
        if not user.password_hash:
            return AuthenticationDecision(AuthenticationStatus.SOCIAL_LOGIN_ONLY, user=user)
        if not password_hasher.verify(plain_password, user.password_hash):
            return AuthenticationDecision(AuthenticationStatus.PASSWORD_MISMATCH, user=user)
        return self.token_session_issuer.finalize_login(user, eligibility)

    def evaluate_oauth_login(self, user) -> AuthenticationDecision:
        eligibility = evaluate_authentication_eligibility(user)
        rejection = self.rejection_decision(user, eligibility)
        if rejection is not None:
            return rejection
        return self.token_session_issuer.finalize_login(user, eligibility)

    @staticmethod
    def rejection_decision(user, eligibility) -> AuthenticationDecision | None:
        """Translate the eligibility policy's specific reason into a status.

        The policy in ``domain.identity.authentication`` is the single source
        of truth for *whether* an account may authenticate; this only maps the
        reason code it returns onto the wire-level status (a locked account is
        surfaced as ``LOCKED``, every other denial collapses to ``INACTIVE``).
        """
        if eligibility.allowed:
            return None
        status = (
            AuthenticationStatus.LOCKED
            if eligibility.reason == REASON_LOCKED
            else AuthenticationStatus.INACTIVE
        )
        return AuthenticationDecision(status, user=user)


__all__ = ["LoginEvaluator"]
