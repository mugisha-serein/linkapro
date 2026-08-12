"""Shared actor/target authorization helpers for account administration."""

from dataclasses import dataclass

from application.identity.errors import UserNotFoundError
from application.identity.shared.ports import AccountRepository
from domain.identity.account import User
from domain.identity.authorization import (
    AccountAdministrationPolicy,
    AccountAdministrationRequiresActor,
    RoleAssignmentContext,
    RoleAssignmentPolicy,
    RoleAssignmentRequiresActor,
)


@dataclass(frozen=True)
class AccountAdministrationContext:
    actor: User
    target: User


def _load_actor_and_target(
    *,
    account_repository: AccountRepository,
    actor_id,
    target_user_id,
) -> AccountAdministrationContext:
    target = account_repository.get_by_id(target_user_id)
    if not target:
        raise UserNotFoundError("User not found")
    if actor_id is None:
        raise AccountAdministrationRequiresActor(
            "Account administration requires an authorizing actor"
        )
    actor = account_repository.get_by_id(actor_id)
    if not actor:
        raise UserNotFoundError("Actor not found")
    return AccountAdministrationContext(actor=actor, target=target)


def load_authorized_account_administration_context(
    *,
    account_repository: AccountRepository,
    actor_id,
    target_user_id,
    policy: AccountAdministrationPolicy | None = None,
) -> AccountAdministrationContext:
    """Load actor + target and enforce the account-administration policy."""
    context = _load_actor_and_target(
        account_repository=account_repository,
        actor_id=actor_id,
        target_user_id=target_user_id,
    )
    (policy or AccountAdministrationPolicy()).ensure_can_administer(
        context.actor, context.target
    )
    return context


def load_authorized_role_assignment_context(
    *,
    account_repository: AccountRepository,
    actor_id,
    target_user_id,
    new_role,
    policy: RoleAssignmentPolicy | None = None,
) -> AccountAdministrationContext:
    """Load actor + target and enforce the role-assignment policy.

    The real ``new_role`` is forwarded so the app layer enforces the same
    escalation/self-assignment rules the aggregate applies — the old shared
    loader hardcoded ``new_role=target.role``, which silently bypassed those
    checks at the application boundary.
    """
    target = account_repository.get_by_id(target_user_id)
    if not target:
        raise UserNotFoundError("User not found")
    if actor_id is None:
        raise RoleAssignmentRequiresActor(
            "Role assignment requires an authorizing actor"
        )
    actor = account_repository.get_by_id(actor_id)
    if not actor:
        raise UserNotFoundError("Actor not found")

    (policy or RoleAssignmentPolicy()).ensure_can_assign(
        RoleAssignmentContext.for_actor(
            target_user_id=target.id,
            current_role=target.role,
            new_role=new_role,
            actor_user_id=actor.id,
            actor_role=actor.role,
        )
    )
    return AccountAdministrationContext(actor=actor, target=target)


def save_and_dispatch(
    *, account_repository: AccountRepository, event_outbox, target: User
) -> None:
    account_repository.save(target)
    for event in target.pull_events():
        event_outbox.dispatch(event)
