"""Request password reset instructions for an email address."""

import uuid
from dataclasses import dataclass
from typing import Protocol

from application.identity.shared.ports import AccountRepository
from domain.identity.credentials import Email


class PasswordResetRequestGateway(Protocol):
    """Delivers a password-reset email for a known, active account.

    This is a pure delivery adapter: the decision about whether an account
    exists and is eligible lives in ``RequestPasswordResetUseCase`` (which
    resolves the account through ``AccountRepository``). The gateway only
    records the delivery, issues the token, and queues the email.
    """

    def request_password_reset(self, user_id: uuid.UUID) -> bool: ...


@dataclass(frozen=True)
class RequestPasswordResetResult:
    queued: bool
    # Why the request was not queued. ``None`` when it was queued or when the
    # delivery adapter reported a failure (the adapter logs its own reason).
    # Set to NO_ACTIVE_ACCOUNT when the account lookup found no active user —
    # lets the caller keep abuse-monitoring telemetry without distinguishing
    # missing from inactive accounts to the outside world.
    reason: str | None = None


NO_ACTIVE_ACCOUNT_REASON = "no_active_account"


class RequestPasswordResetUseCase:
    """Request-time decision for the forgot-password flow.

    The use case owns the request-time decision — normalizing the address and
    answering "does an active account exist for this email?" — through the
    ``AccountRepository`` port, so the recovery gate is not buried in the
    interface layer. The gateway is deliberately thin (see
    ``PasswordResetRequestGateway``): the delivery mechanics (delivery record,
    token issuance, Celery queueing) are infrastructure-bound and live in the
    adapter.

    Abuse protection stays at the HTTP boundary on purpose: the IP and
    email-hash rate limits are DRF throttles keyed on transport attributes the
    application layer must not see, and every outcome (existing / missing /
    inactive / queued / deferred) surfaces the same generic response to the
    caller so the flow never enumerates accounts.
    """

    def __init__(
        self,
        *,
        account_repository: AccountRepository,
        gateway: PasswordResetRequestGateway,
    ) -> None:
        self.account_repository = account_repository
        self.gateway = gateway

    def execute(self, *, email: str) -> RequestPasswordResetResult:
        # Email normalizes (strip + lowercase) and validates; an invalid
        # address raises InvalidEmailError, which the view turns into the same
        # generic response (never a per-address signal).
        account_key = Email(email)
        user = self.account_repository.get_by_email(account_key)
        if not user or not user.is_active:
            # Generic fail-closed: never distinguish missing from inactive to
            # the caller — but surface the skip reason for abuse telemetry.
            return RequestPasswordResetResult(
                queued=False, reason=NO_ACTIVE_ACCOUNT_REASON
            )
        queued = self.gateway.request_password_reset(user_id=user.id)
        return RequestPasswordResetResult(queued=queued)


__all__ = [
    "NO_ACTIVE_ACCOUNT_REASON",
    "PasswordResetRequestGateway",
    "RequestPasswordResetResult",
    "RequestPasswordResetUseCase",
]
