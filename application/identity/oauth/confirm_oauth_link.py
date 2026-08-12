"""Confirm a deferred Google auto-link with the account owner's password.

Completes the flow that ``GoogleLoginUseCase`` deliberately interrupts with
``OAuthAccountLinkRequiresConfirmation``: the account owner proves knowledge
of the account password, then the deferred Google login command is re-executed
with the password-confirmation flag set so the link and session can be issued.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace

from application.identity.errors import (
    InvalidCredentialsError,
    OAuthLinkGrantInvalidError,
)
from application.identity.oauth.google_login import (
    GoogleLoginResult,
    GoogleLoginUseCase,
)
from application.identity.shared.ports import (
    AccountRepository,
    Clock,
    PasswordHasher,
    PendingOAuthLinkStore,
)
from domain.identity.credentials import PlainPassword


@dataclass(frozen=True)
class ConfirmOAuthLinkCommand:
    grant: str = field(repr=False)
    password: PlainPassword = field(repr=False)


class ConfirmOAuthLinkUseCase:
    def __init__(
        self,
        *,
        pending_link_store: PendingOAuthLinkStore,
        google_login_use_case: GoogleLoginUseCase,
        account_repository: AccountRepository,
        password_hasher: PasswordHasher,
        clock: Clock,
    ) -> None:
        self.pending_link_store = pending_link_store
        self.google_login_use_case = google_login_use_case
        self.account_repository = account_repository
        self.password_hasher = password_hasher
        self.clock = clock

    def execute(self, cmd: ConfirmOAuthLinkCommand) -> GoogleLoginResult:
        # Read the grant to verify the account password against the deferred
        # command; the grant is not yet consumed.
        link = self.pending_link_store.get(cmd.grant)
        if link is None:
            raise OAuthLinkGrantInvalidError("OAuth link grant is invalid")

        now = self.clock.now()
        if link.expires_at <= now:
            self.pending_link_store.consume(cmd.grant)
            raise OAuthLinkGrantInvalidError("OAuth link grant has expired")

        account = self.account_repository.get_by_email(link.command.identity.email)
        if account is None or not account.password_hash:
            # Keep timing consistent for missing or password-less accounts.
            self.password_hasher.verify_against_dummy(cmd.password)
            raise InvalidCredentialsError("Invalid credentials")
        if not self.password_hasher.verify(cmd.password, account.password_hash):
            raise InvalidCredentialsError("Invalid credentials")

        # Atomically claim the grant BEFORE re-running the login so it is
        # single-use by construction: exactly one concurrent confirmation wins
        # the take, and every other caller sees a missing grant and fails
        # closed instead of issuing a second login. (The password check above
        # may run on a stale read if a sibling request already claimed the
        # grant — the claim below still gates the actual login.)
        claimed = self.pending_link_store.take(cmd.grant)
        if claimed is None:
            raise OAuthLinkGrantInvalidError("OAuth link grant is invalid")

        # Re-run the OAuth login with the confirmation flag set. The linking
        # decision is re-derived fresh, so any state change since the callback
        # (identity claimed elsewhere, email mismatch, ...) fails closed here.
        authorized_command = replace(claimed.command, step_up_password_verified=True)
        result = self.google_login_use_case.execute(authorized_command)
        return result


__all__ = ["ConfirmOAuthLinkCommand", "ConfirmOAuthLinkUseCase"]
