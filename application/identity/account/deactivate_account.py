"""Deactivate an identity account."""

from application.identity.account.deactivate_account_command import (
    DeactivateUserCommand,
)
from application.identity.authorization._account_administration import (
    load_authorized_account_administration_context,
    save_and_dispatch,
)
from application.identity.sessions import RevokeAllSessionsUseCase
from application.identity.shared.ports import (
    AccountRepository,
    Clock,
    EventOutbox,
    IdentityUnitOfWork,
)
from domain.identity.authorization import AccountAdministrationPolicy


class DeactivateAccountUseCase:
    def __init__(
        self,
        *,
        account_repository: AccountRepository,
        event_outbox: EventOutbox,
        clock: Clock,
        unit_of_work: IdentityUnitOfWork,
        revoke_all_sessions_use_case: RevokeAllSessionsUseCase,
        account_administration_policy: AccountAdministrationPolicy | None = None,
    ) -> None:
        self.account_repository = account_repository
        self.event_outbox = event_outbox
        self.clock = clock
        self.unit_of_work = unit_of_work
        self.revoke_all_sessions_use_case = revoke_all_sessions_use_case
        self.account_administration_policy = (
            account_administration_policy or AccountAdministrationPolicy()
        )

    def execute(self, cmd: DeactivateUserCommand) -> None:
        context = load_authorized_account_administration_context(
            account_repository=self.account_repository,
            actor_id=cmd.actor_id,
            target_user_id=cmd.user_id,
            policy=self.account_administration_policy,
        )
        with self.unit_of_work as unit_of_work:
            context.target.deactivate(
                now=self.clock.now(),
                actor_user_id=context.actor.id,
                reason=cmd.reason,
            )
            save_and_dispatch(
                account_repository=self.account_repository,
                event_outbox=self.event_outbox,
                target=context.target,
            )
            unit_of_work.commit()
        # Post-commit side effect — see ChangePasswordUseCase: session
        # revocation writes Redis family blacklists that cannot roll back, so
        # it runs only after the DB transaction commits. The auth_token_version
        # rotation committed with the deactivation is the backstop if it fails.
        self.revoke_all_sessions_use_case.execute(
            user_id=context.target.id,
            reason="account_deactivated",
        )


__all__ = ["DeactivateAccountUseCase"]
