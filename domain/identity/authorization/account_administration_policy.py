"""Account administration policy.

Gates the non-role lifecycle actions (suspend / restore / reactivate /
unlock / deactivate) that previously piggybacked on ``RoleAssignmentPolicy``.
Account administration is its own authorization concern: the actor must hold
the ``ADMINISTER_ACCOUNT`` permission, which today only the ADMIN role carries.
Keeping it separate from role assignment lets the two policies evolve
independently (e.g. a support role that may suspend accounts but never change
roles) without the role-assignment escalation rules leaking into account
administration.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

from .authorization_errors import (
    AccountAdministrationDenied,
    AccountAdministrationRequiresActor,
)
from .permission import Permission
from .role_permissions import permissions_for_role

if TYPE_CHECKING:  # pragma: no cover - type-only import, avoids cycles
    from domain.identity.account import User


class AccountAdministrationPolicy:
    """Decides whether an actor may administer a target account."""

    def can_administer_account(self, actor: "User | None", target: "User") -> bool:
        """Return whether ``actor`` may administer ``target``'s account.

        ``target`` is accepted (rather than dropped) so the policy can express
        target-relative rules later (e.g. an admin may not suspend themselves,
        or tenant scoping) without changing call sites.
        """
        del target  # reserved for target-relative rules
        if actor is None:
            return False
        return Permission.ADMINISTER_ACCOUNT in permissions_for_role(actor.role)

    def ensure_can_administer(self, actor: "User | None", target: "User") -> None:
        """Raise if ``actor`` may not administer ``target``'s account."""
        if actor is None:
            raise AccountAdministrationRequiresActor(
                "Account administration requires an authorizing actor"
            )
        if not self.can_administer_account(actor, target):
            raise AccountAdministrationDenied(
                "Account administration requires the administer-account permission"
            )
