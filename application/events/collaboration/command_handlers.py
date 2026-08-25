"""Collaboration command handlers for the event planning application layer.

Every handler enforces authorization before touching entities.
"""

import uuid

from application.events.collaboration.commands import (
    ChangeCollaboratorRoleCommand,
    InviteCollaboratorCommand,
    ReactivateCollaboratorCommand,
    RemoveCollaboratorCommand,
)
from application.events.collaboration.dtos import CollaboratorDTO
from application.events.collaboration.mappers import to_collaborator_dto
from application.events.shared.authorization import (
    AuthorizationError,
    require_owner,
)
from domain.events.collaboration.entity import Collaborator
from domain.events.collaboration.errors import (
    CannotModifyOwner,
    CollaboratorAlreadyExists,
    CollaboratorNotFound,
)
from domain.events.collaboration.events import (
    CollaboratorInvited,
    CollaboratorRemoved,
    CollaboratorRoleChanged,
)
from domain.events.collaboration.interfaces import CollaboratorRepository
from domain.events.collaboration.value_objects import CollaboratorRole
from domain.events.event.interfaces import IEventRepository
from domain.shared.utils import utc_now


class CollaborationCommandHandlers:
    def __init__(
        self,
        collaborator_repo: CollaboratorRepository,
        event_repo: IEventRepository,
        event_dispatcher,
    ):
        self.collaborator_repo = collaborator_repo
        self.event_repo = event_repo
        self.event_dispatcher = event_dispatcher

    def invite_collaborator(self, cmd: InviteCollaboratorCommand) -> CollaboratorDTO:
        """Invite a collaborator to an event.

        Enforces:
        - Only the event owner can invite
        - Cannot invite yourself
        - Cannot invite the event owner
        - vendor_read requires vendor_profile_id
        """
        event = self.event_repo.get_by_id(cmd.event_id)
        if not event:
            raise ValueError("Event not found")

        # Authorization: only owner can invite
        require_owner(event_planner_id=event.planner_id, actor_id=cmd.actor_id)

        # Domain rules: self-invite and owner-invite guards
        Collaborator.validate_cannot_invite_self(cmd.invitee_id, cmd.actor_id)
        Collaborator.validate_cannot_invite_owner(cmd.invitee_id, event.planner_id)

        # Check for existing active collaborator
        existing = self.collaborator_repo.get_by_event_and_user(
            cmd.event_id, cmd.invitee_id
        )
        if existing and existing.is_active:
            raise CollaboratorAlreadyExists(
                "This user is already a collaborator on this event."
            )

        now = utc_now()

        # If previously removed, reactivate instead of creating new
        if existing and not existing.is_active:
            existing.reactivate()
            existing.change_role(CollaboratorRole(cmd.role))
            existing.set_invited_by(cmd.actor_id)
            saved = self.collaborator_repo.save(existing)
        else:
            role = CollaboratorRole(cmd.role)

            # Validate role/profile binding
            if role == CollaboratorRole.VENDOR_READ and cmd.vendor_profile_id is None:
                raise AuthorizationError(
                    "vendor_read role requires a vendor_profile_id."
                )
            if (
                role == CollaboratorRole.CO_PLANNER
                and cmd.vendor_profile_id is not None
            ):
                raise AuthorizationError(
                    "co_planner role cannot have a vendor_profile_id."
                )

            collaborator = Collaborator(
                id=uuid.uuid4(),
                event_id=cmd.event_id,
                user_id=cmd.invitee_id,
                role=role,
                invited_by_id=cmd.actor_id,
                vendor_profile_id=cmd.vendor_profile_id,
            )
            saved = self.collaborator_repo.save(collaborator)

        self.event_dispatcher.dispatch(
            CollaboratorInvited(
                event_id=saved.event_id,
                user_id=saved.user_id,
                role=saved.role.value,
                invited_by_id=saved.invited_by_id,
                occurred_at=now,
            )
        )
        return to_collaborator_dto(saved)

    def remove_collaborator(self, cmd: RemoveCollaboratorCommand) -> None:
        """Remove a collaborator from an event.

        Enforces:
        - Only the event owner can remove collaborators
        - Cannot remove the event owner
        """
        event = self.event_repo.get_by_id(cmd.event_id)
        if not event:
            raise ValueError("Event not found")

        require_owner(event_planner_id=event.planner_id, actor_id=cmd.actor_id)

        collaborator = self.collaborator_repo.get_by_id(cmd.collaborator_id)
        if not collaborator or collaborator.event_id != cmd.event_id:
            raise CollaboratorNotFound("Collaborator not found.")

        if collaborator.user_id == event.planner_id:
            raise CannotModifyOwner("Cannot remove the event owner.")

        now = utc_now()
        collaborator.remove()
        self.collaborator_repo.save(collaborator)

        self.event_dispatcher.dispatch(
            CollaboratorRemoved(
                event_id=collaborator.event_id,
                user_id=collaborator.user_id,
                removed_by_id=cmd.actor_id,
                occurred_at=now,
            )
        )

    def change_role(self, cmd: ChangeCollaboratorRoleCommand) -> CollaboratorDTO:
        """Change a collaborator's role.

        Enforces:
        - Only the event owner can change roles
        - Cannot change the event owner's role
        """
        event = self.event_repo.get_by_id(cmd.event_id)
        if not event:
            raise ValueError("Event not found")

        require_owner(event_planner_id=event.planner_id, actor_id=cmd.actor_id)

        collaborator = self.collaborator_repo.get_by_id(cmd.collaborator_id)
        if not collaborator or collaborator.event_id != cmd.event_id:
            raise CollaboratorNotFound("Collaborator not found.")

        if collaborator.user_id == event.planner_id:
            raise CannotModifyOwner("Cannot change the event owner's role.")

        old_role = collaborator.role
        now = utc_now()
        collaborator.change_role(CollaboratorRole(cmd.new_role))
        saved = self.collaborator_repo.save(collaborator)

        self.event_dispatcher.dispatch(
            CollaboratorRoleChanged(
                event_id=saved.event_id,
                user_id=saved.user_id,
                old_role=old_role.value,
                new_role=saved.role.value,
                occurred_at=now,
            )
        )
        return to_collaborator_dto(saved)

    def reactivate(self, cmd: ReactivateCollaboratorCommand) -> CollaboratorDTO:
        """Reactivate a removed collaborator.

        Re-validates all role/vendor invariants.
        """
        event = self.event_repo.get_by_id(cmd.event_id)
        if not event:
            raise ValueError("Event not found")

        require_owner(event_planner_id=event.planner_id, actor_id=cmd.actor_id)

        collaborator = self.collaborator_repo.get_by_id(cmd.collaborator_id)
        if not collaborator or collaborator.event_id != cmd.event_id:
            raise CollaboratorNotFound("Collaborator not found.")

        now = utc_now()
        collaborator.reactivate()
        saved = self.collaborator_repo.save(collaborator)

        self.event_dispatcher.dispatch(
            CollaboratorInvited(
                event_id=saved.event_id,
                user_id=saved.user_id,
                role=saved.role.value,
                invited_by_id=saved.invited_by_id,
                occurred_at=now,
            )
        )
        return to_collaborator_dto(saved)
