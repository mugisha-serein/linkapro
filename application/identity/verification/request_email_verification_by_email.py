"""Request an email verification challenge by address (unauthenticated retry).

New accounts register unverified (``PENDING_VERIFICATION``) and cannot log in
until their email is verified, so the only way to recover a missed/failed
verification email is a public endpoint keyed on the address itself. This use
case owns that decision: it resolves the account and dispatches only when an
*unverified* account owns the address. Callers must keep the boolean return
value off the wire — the HTTP boundary always answers generically so the
endpoint cannot be used to enumerate registered addresses.
"""

import uuid
from typing import Protocol

from application.identity.errors import UserNotFoundError
from application.identity.shared.ports import AccountRepository
from application.identity.verification.request_email_verification import (
    RequestEmailVerificationResult,
)
from domain.identity.credentials import Email


class EmailVerificationRequester(Protocol):
    def execute(self, *, user_id: uuid.UUID) -> RequestEmailVerificationResult: ...


class RequestEmailVerificationByEmailUseCase:
    def __init__(
        self,
        *,
        account_repository: AccountRepository,
        request_verification: EmailVerificationRequester,
    ) -> None:
        self.account_repository = account_repository
        self.request_verification = request_verification

    def execute(self, *, email: Email) -> bool:
        user = self.account_repository.get_by_email(email)
        if user is None or user.is_verified:
            return False
        try:
            self.request_verification.execute(user_id=user.id)
        except UserNotFoundError:
            # Race: the account was deleted between the lookup and the dispatch.
            # Treat it like an unknown address so the caller's anti-enumeration
            # contract (generic response) cannot be turned into a 500.
            return False
        return True


__all__ = ["EmailVerificationRequester", "RequestEmailVerificationByEmailUseCase"]
