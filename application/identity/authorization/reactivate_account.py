"""Reactivate a deactivated identity account."""

from application.identity.authorization.reactivate_account_command import (
    ReactivateAccountCommand,
)
from application.identity.shared.ports import (
    AccountRepository,
    Clock,
    EventOutbox,
    IdentityUnitOfWork,
)
from domain.identity.authorization import AccountAdministrationPolicy

from ._account_administration import (
    load_authorized_account_administration_context,
    save_and_dispatch,
)


class ReactivateAccountUseCase:
    def __init__(
        self,
        *,
        account_repository: AccountRepository,
        event_outbox: EventOutbox,
        clock: Clock,
        unit_of_work: IdentityUnitOfWork,
        account_administration_policy: AccountAdministrationPolicy | None = None,
    ) -> None:
        self.account_repository = account_repository
        self.event_outbox = event_outbox
        self.clock = clock
        self.unit_of_work = unit_of_work
        self.account_administration_policy = (
            account_administration_policy or AccountAdministrationPolicy()
        )

    def execute(self, cmd: ReactivateAccountCommand) -> None:
        context = load_authorized_account_administration_context(
            account_repository=self.account_repository,
            actor_id=cmd.actor_id,
            target_user_id=cmd.target_user_id,
            policy=self.account_administration_policy,
        )
        with self.unit_of_work as unit_of_work:
            context.target.activate(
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


__all__ = ["ReactivateAccountUseCase"]
