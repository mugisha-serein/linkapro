"""Assign a role to an identity account."""

from application.identity.authorization.assign_role_command import AssignRoleCommand
from application.identity.shared.ports import (
    AccountRepository,
    Clock,
    EventOutbox,
    IdentityUnitOfWork,
)
from domain.identity.authorization import RoleAssignmentPolicy

from ._account_administration import (
    load_authorized_role_assignment_context,
    save_and_dispatch,
)


class AssignRoleUseCase:
    def __init__(
        self,
        *,
        account_repository: AccountRepository,
        event_outbox: EventOutbox,
        clock: Clock,
        unit_of_work: IdentityUnitOfWork,
        role_assignment_policy: RoleAssignmentPolicy | None = None,
    ) -> None:
        self.account_repository = account_repository
        self.event_outbox = event_outbox
        self.clock = clock
        self.unit_of_work = unit_of_work
        self.role_assignment_policy = role_assignment_policy or RoleAssignmentPolicy()

    def execute(self, cmd: AssignRoleCommand) -> None:
        context = load_authorized_role_assignment_context(
            account_repository=self.account_repository,
            actor_id=cmd.actor_id,
            target_user_id=cmd.target_user_id,
            new_role=cmd.new_role,
            policy=self.role_assignment_policy,
        )
        with self.unit_of_work as unit_of_work:
            context.target.change_role(
                cmd.new_role,
                actor_user_id=context.actor.id,
                actor_role=context.actor.role,
                reason=cmd.reason,
                now=self.clock.now(),
            )
            save_and_dispatch(
                account_repository=self.account_repository,
                event_outbox=self.event_outbox,
                target=context.target,
            )
            unit_of_work.commit()


__all__ = ["AssignRoleUseCase"]
