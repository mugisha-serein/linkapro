"""Issue a short-lived step-up access token after password re-authentication.

Sensitive account actions (disabling MFA, regenerating recovery codes)
must be protected by a fresh step-up grant. A step-up grant is an access
token carrying the ``step_up`` claim with a short lifetime; it is only
issued after the caller proves knowledge of the current password.
"""

import uuid

from application.identity.errors import InvalidCredentialsError, UserNotFoundError
from application.identity.shared.dtos.token_claims import StepUpTokenRequest
from application.identity.shared.ports import (
    AccountRepository,
    IdentityTokenService,
    PasswordHasher,
)
from domain.identity.credentials import PlainPassword
from domain.identity.sessions import TokenFamily


class StepUpAccessUseCase:
    def __init__(
        self,
        *,
        account_repository: AccountRepository,
        password_hasher: PasswordHasher,
        token_service: IdentityTokenService,
    ) -> None:
        self.account_repository = account_repository
        self.password_hasher = password_hasher
        self.token_service = token_service

    def execute(
        self,
        *,
        user_id: uuid.UUID,
        plain_password: PlainPassword,
        original_token: str,
    ) -> str:
        user = self.account_repository.get_by_id(user_id)
        if not user:
            raise UserNotFoundError("User not found")
        if not user.password_hash or not self.password_hasher.verify(
            plain_password,
            user.password_hash,
        ):
            # Keep timing consistent for password-less accounts.
            self.password_hasher.verify_against_dummy(plain_password)
            raise InvalidCredentialsError("Invalid credentials")

        claims = self.token_service.inspect_access_token(
            original_token,
            context="step_up_token_issue",
        )
        if claims.user_id != str(user.id):
            raise InvalidCredentialsError("Token account mismatch")

        return self.token_service.issue_step_up_token(
            StepUpTokenRequest(
                claims=claims,
                jti=TokenFamily(claims.family).next_token_id(),
            )
        )


__all__ = ["StepUpAccessUseCase"]
