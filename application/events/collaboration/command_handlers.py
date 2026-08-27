"""Collaboration command handlers for the event planning application layer.

Key architectural separation:
  - INVITATION   = request to establish a collaboration (does NOT grant access)
  - COLLABORATION = active relationship between a user/vendor and an event
  - AUTHORIZATION = determines what the relationship is allowed to do

Every handler enforces authorization before touching entities.
"""

import uuid

from application.events.collaboration.commands import (
    AcceptCollaborationInvitationCommand,
    CancelCollaborationInvitationCommand,
    ChangeCollaboratorRoleCommand,
    DeclineCollaborationInvitationCommand,
    InviteCollaboratorCommand,
    ReactivateCollaboratorCommand,
    RemoveCollaboratorCommand,
    ResendInvitationCommand,
)
from application.events.collaboration.dtos import CollaboratorDTO, CollaboratorInvitationDTO
from application.events.collaboration.mappers import to_collaborator_dto, to_invitation_dto
from application.events.shared.authorization import (
    AuthorizationError,
    require_owner,
)
from domain.events.collaboration.entity import Collaborator
from domain.events.collaboration.errors import (
    CannotModifyOwner,
    CollaboratorAlreadyExists,
    CollaboratorNotFound,
    EventNotActiveForInvitations,
)
from domain.events.collaboration.events import (
    CollaborationActivated,
    CollaborationReactivated,
    CollaborationRemoved,
    CollaboratorRoleChanged,
)
from domain.events.collaboration.interfaces import CollaboratorRepository
from domain.events.collaboration.invitation import (
    CollaboratorInvitation,
    DuplicateInvitationPending,
    InvitationAlreadyAccepted,
    InvitationAlreadyDeclined,
    InvitationExpired,
    InvitationNotFound,
)
from domain.events.collaboration.invitation_events import (
    CollaborationInvitationAccepted,
    CollaborationInvitationDeclined,
    CollaborationInvitationResent,
    CollaborationInvitationRevoked,
    CollaborationInvitationSent,
)
from domain.events.collaboration.invitation_interfaces import (
    CollaboratorInvitationRepository,
)
from domain.events.collaboration.value_objects import CollaboratorRole, InvitationStatus
from domain.events.event.interfaces import IEventRepository
from domain.shared.utils import utc_now


class CollaborationCommandHandlers:
    def __init__(
        self,
        collaborator_repo: CollaboratorRepository,
        invitation_repo: CollaboratorInvitationRepository,
        event_repo: IEventRepository,
        event_dispatcher,
    ):
        self.collaborator_repo = collaborator_repo
        self.invitation_repo = invitation_repo
        self.event_repo = event_repo
        self.event_dispatcher = event_dispatcher

    def invite_collaborator(self, cmd: InviteCollaboratorCommand) -> CollaboratorInvitationDTO:
        """Create a PENDING invitation to collaborate.

        This does NOT create a collaboration.  The invitation must be
        accepted before the invitee gains event access.

        Enforces:
        - Only ACTIVE events may create new invitations
        - Only the event owner can invite
        - Cannot invite yourself
        - Cannot invite the event owner
        - vendor_read requires vendor_profile_id
        - No duplicate pending invitations for same user/event
        """
        event = self.event_repo.get_by_id(cmd.event_id)
        if not event:
            raise ValueError("Event not found")

        # ── Lifecycle gate: only ACTIVE events can create invitations ──
        # Do not allow invitations to deleted, cancelled, completed,
        # or archived events.
        if event.is_deleted:
            raise EventNotActiveForInvitations(
                "Cannot create invitations for a deleted event. "
                "Only ACTIVE events may have new collaboration invitations."
            )
        if event.status.value != "active":
            raise EventNotActiveForInvitations(
                f"Cannot create invitations for a '{event.status.value}' event. "
                "Only ACTIVE events may have new collaboration invitations."
            )

        # Authorization: only owner can invite
        require_owner(event_planner_id=event.planner_id, actor_id=cmd.actor_id)

        # Domain rules: self-invite and owner-invite guards
        Collaborator.validate_cannot_invite_self(cmd.invitee_id, cmd.actor_id)
        Collaborator.validate_cannot_invite_owner(cmd.invitee_id, event.planner_id)

        # Check for existing active collaboration
        existing_collab = self.collaborator_repo.get_by_event_and_user(
            cmd.event_id, cmd.invitee_id
        )
        if existing_collab and existing_collab.is_active:
            raise CollaboratorAlreadyExists(
                "This user is already a collaborator on this event."
            )

        # Check for existing pending invitation
        existing_invite = self.invitation_repo.get_pending_by_event_and_user(
            cmd.event_id, cmd.invitee_id
        )
        if existing_invite:
            raise DuplicateInvitationPending(
                "A pending invitation already exists for this user."
            )

        role = CollaboratorRole(cmd.role)

        # Validate role/profile binding
        if role == CollaboratorRole.VENDOR and cmd.vendor_profile_id is None:
            raise AuthorizationError(
                "vendor role requires a vendor_profile_id."
            )
        if (
            role == CollaboratorRole.CO_PLANNER
            and cmd.vendor_profile_id is not None
        ):
            raise AuthorizationError(
                "co_planner role cannot have a vendor_profile_id."
            )

        now = utc_now()

        invitation = CollaboratorInvitation(
            id=uuid.uuid4(),
            event_id=cmd.event_id,
            inviter_id=cmd.actor_id,
            invitee_id=cmd.invitee_id,
            role=role,
            vendor_profile_id=cmd.vendor_profile_id,
        )
        # Validate that the status is a proper enum value (defense in depth).
        if not isinstance(invitation.status, InvitationStatus):
            raise ValueError(
                f"Invalid invitation status: {invitation.status!r}. "
                "Must be a valid InvitationStatus enum value."
            )
        saved = self.invitation_repo.save(invitation)

        self.event_dispatcher.dispatch(
            CollaborationInvitationSent(
                event_id=saved.event_id,
                invitee_id=saved.invitee_id,
                role=saved.role.value,
                invited_by_id=saved.inviter_id,
                invitation_id=saved.id,
                occurred_at=now,
            )
        )
        return to_invitation_dto(saved)

    def accept_invitation(
        self, cmd: AcceptCollaborationInvitationCommand
    ) -> tuple[CollaboratorDTO, bool]:
        """Accept a pending collaboration invitation.

        ATOMIC FLOW (matches spec exactly):

            Interface
              ↓ AcceptInvitationCommand
            Application handler
              ↓ Load invitation
              ↓ Verify authenticated actor is the intended invitee
              ↓ Verify invitation is PENDING
              ↓ Verify invitation is not expired/revoked
              ↓ Domain accepts invitation
              ↓ Create/activate Collaboration
              ↓ Persist invitation + collaboration atomically
              ↓ Dispatch domain events through existing outbox/UoW
              ↓ Return (DTO, is_new)

        Acceptance is ATOMIC: either:
          Invitation = ACCEPTED  AND  Collaboration = ACTIVE
        or neither change is committed.

        Re-entrancy guard: if an active collaboration already exists
        for this user/event, the invitation is marked ACCEPTED but no
        duplicate collaboration is created.

        Returns:
            A tuple of (CollaboratorDTO, is_new) where is_new indicates
            whether a new collaboration was created (True) or an existing
            one was returned (False, idempotent acceptance).
        """
        event = self.event_repo.get_by_id(cmd.event_id)
        if not event:
            raise ValueError("Event not found")

        invitation = self.invitation_repo.get_by_id(cmd.invitation_id)
        if not invitation:
            raise InvitationNotFound("Invitation not found.")

        # ── Verify authenticated actor is the intended invitee ──
        if invitation.invitee_id != cmd.actor_id:
            raise AuthorizationError(
                "Only the invitee can accept this invitation."
            )

        # ── Verify event match (defense in depth) ──
        if invitation.event_id != cmd.event_id:
            raise InvitationNotFound("Invitation not found for this event.")

        # ── Idempotent acceptance ──
        # If the invitation is already ACCEPTED, return the existing
        # collaboration without creating a duplicate.  This makes
        # repeated acceptance safe and idempotent.
        # No domain events dispatched — no state change.
        if invitation.status == InvitationStatus.ACCEPTED:
            existing_collab = self.collaborator_repo.get_by_event_and_user(
                invitation.event_id, invitation.invitee_id
            )
            if existing_collab:
                return (to_collaborator_dto(existing_collab), False)
            # Invitation was accepted but collaboration is missing
            # (edge case — fall through to create it).

        # ── Domain accepts invitation (validates PENDING + not expired) ──
        invitation.accept()

        now = utc_now()

        # ── Re-entrancy guard: skip collaboration if already active ──
        existing_collab = self.collaborator_repo.get_by_event_and_user(
            invitation.event_id, invitation.invitee_id
        )
        if existing_collab and existing_collab.is_active:
            # Invitation is ACCEPTED, but no duplicate collaboration.
            # No domain events dispatched — no state change.
            self.invitation_repo.save(invitation)
            return (to_collaborator_dto(existing_collab), False)

        # ── Create/activate Collaboration ──
        collaborator = Collaborator(
            id=uuid.uuid4(),
            event_id=invitation.event_id,
            user_id=invitation.invitee_id,
            role=invitation.role,
            invited_by_id=invitation.inviter_id,
            vendor_profile_id=invitation.vendor_profile_id,
            activated_at=now,
        )
        saved_collab = self.collaborator_repo.save(collaborator)

        # ── Persist invitation + collaboration atomically ──
        # (Both saves happen inside the same transaction.atomic() savepoint
        # managed by the UoW in the view layer. If any exception occurs,
        # the entire transaction is rolled back — neither is persisted.)
        self.invitation_repo.save(invitation)

        # ── Dispatch domain events through existing outbox/UoW ──
        # Both the invitation acceptance AND the collaboration creation
        # are real state changes that must be recorded.
        self.event_dispatcher.dispatch(
            CollaborationInvitationAccepted(
                event_id=invitation.event_id,
                invitee_id=invitation.invitee_id,
                role=invitation.role.value,
                invitation_id=invitation.id,
                occurred_at=now,
            )
        )
        self.event_dispatcher.dispatch(
            CollaborationActivated(
                event_id=invitation.event_id,
                user_id=invitation.invitee_id,
                role=invitation.role.value,
                invited_by_id=invitation.inviter_id,
                collaboration_id=saved_collab.id,
                invitation_id=invitation.id,
                occurred_at=now,
            )
        )

        # ── Return DTO ──
        return (to_collaborator_dto(saved_collab), True)

    def decline_invitation(
        self, cmd: DeclineCollaborationInvitationCommand
    ) -> None:
        """Decline a pending collaboration invitation.

        FLOW:
            Interface
              ↓ DeclineInvitationCommand
            Application handler
              ↓ Load invitation
              ↓ Verify authenticated actor is the intended invitee
              ↓ Verify invitation is PENDING
              ↓ Verify invitation is not expired/revoked
              ↓ Domain declines invitation (PENDING → DECLINED)
              ↓ Persist invitation atomically
              ↓ Dispatch domain events through existing outbox/UoW

        CRITICAL INVARIANTS:
        - Only the intended invitee can decline
        - No collaboration is created or modified
        - Declining an invitation does NOT grant event access
        - DECLINED is a terminal state — no further transitions allowed
        """
        event = self.event_repo.get_by_id(cmd.event_id)
        if not event:
            raise ValueError("Event not found")

        invitation = self.invitation_repo.get_by_id(cmd.invitation_id)
        if not invitation:
            raise InvitationNotFound("Invitation not found.")

        # ── Verify authenticated actor is the intended invitee ──
        if invitation.invitee_id != cmd.actor_id:
            raise AuthorizationError(
                "Only the invitee can decline this invitation."
            )

        # ── Verify event match (defense in depth) ──
        if invitation.event_id != cmd.event_id:
            raise InvitationNotFound("Invitation not found for this event.")

        # ── Domain declines invitation (validates PENDING) ──
        invitation.decline()

        now = utc_now()

        # ── Persist invitation ──
        self.invitation_repo.save(invitation)

        # ── Dispatch domain events through existing outbox/UoW ──
        self.event_dispatcher.dispatch(
            CollaborationInvitationDeclined(
                event_id=invitation.event_id,
                invitee_id=invitation.invitee_id,
                invitation_id=invitation.id,
                occurred_at=now,
            )
        )

        # ── No collaboration is created or modified ──
        # Declining an invitation does NOT grant event access.

    def revoke_invitation(
        self, cmd: CancelCollaborationInvitationCommand
    ) -> None:
        """Revoke a pending collaboration invitation (inviter retracts).

        FLOW:
            Interface
              ↓ CancelCollaborationInvitationCommand
            Application handler
              ↓ Load invitation
              ↓ Verify authenticated actor is the event owner
              ↓ Verify invitation is PENDING
              ↓ Verify invitation is not expired
              ↓ Domain revokes invitation (PENDING → REVOKED)
              ↓ Persist invitation atomically
              ↓ Dispatch domain events through existing outbox/UoW

        CRITICAL INVARIANTS:
        - Only the event owner can revoke
        - No collaboration is created or modified
        - A revoked invitation cannot later be accepted
        - REVOKED is a terminal state — no further transitions allowed
        """
        event = self.event_repo.get_by_id(cmd.event_id)
        if not event:
            raise ValueError("Event not found")

        # ── Verify authenticated actor is the event owner ──
        require_owner(event_planner_id=event.planner_id, actor_id=cmd.actor_id)

        invitation = self.invitation_repo.get_by_id(cmd.invitation_id)
        if not invitation:
            raise InvitationNotFound("Invitation not found.")

        # ── Verify event match (defense in depth) ──
        if invitation.event_id != cmd.event_id:
            raise InvitationNotFound("Invitation not found for this event.")

        # ── Domain revokes invitation (validates PENDING + not expired) ──
        invitation.revoke()

        now = utc_now()

        # ── Persist invitation ──
        self.invitation_repo.save(invitation)

        # ── Dispatch domain events through existing outbox/UoW ──
        self.event_dispatcher.dispatch(
            CollaborationInvitationRevoked(
                event_id=invitation.event_id,
                invitee_id=invitation.invitee_id,
                invitation_id=invitation.id,
                revoked_by_id=cmd.actor_id,
                occurred_at=now,
            )
        )

        # ── A revoked invitation cannot later be accepted ──
        # The accept() method checks for REVOKED status and rejects.

    def resend_invitation(
        self, cmd: ResendInvitationCommand
    ) -> CollaboratorInvitationDTO:
        """Resend a pending collaboration invitation.

        FLOW:
            Interface
              ↓ ResendInvitationCommand
            Application handler
              ↓ Load invitation
              ↓ Verify authenticated actor is the event owner
              ↓ Verify invitation is PENDING
              ↓ Domain resends invitation (new token + reset expiry)
              ↓ Persist invitation
              ↓ Dispatch domain events through existing outbox/UoW
              ↓ Return DTO (WITHOUT exposing the new token)

        SECURITY INVARIANTS:
        - Only the event owner can resend
        - Previous token is completely invalidated
        - New token is cryptographically secure (secrets.token_urlsafe)
        - Token is NEVER logged or exposed in API responses
        - Only one valid token exists at any time
        - Invitation remains PENDING (status unchanged)
        - Expiry is reset to default window
        """
        event = self.event_repo.get_by_id(cmd.event_id)
        if not event:
            raise ValueError("Event not found")

        # ── Verify authenticated actor is the event owner ──
        require_owner(event_planner_id=event.planner_id, actor_id=cmd.actor_id)

        invitation = self.invitation_repo.get_by_id(cmd.invitation_id)
        if not invitation:
            raise InvitationNotFound("Invitation not found.")

        # ── Verify event match (defense in depth) ──
        if invitation.event_id != cmd.event_id:
            raise InvitationNotFound("Invitation not found for this event.")

        # ── Domain resends invitation (validates PENDING) ──
        invitation.resend()

        now = utc_now()

        # ── Persist invitation ──
        saved = self.invitation_repo.save(invitation)

        # ── Dispatch domain events through existing outbox/UoW ──
        self.event_dispatcher.dispatch(
            CollaborationInvitationResent(
                event_id=invitation.event_id,
                invitee_id=invitation.invitee_id,
                role=invitation.role.value,
                invited_by_id=invitation.inviter_id,
                invitation_id=invitation.id,
                occurred_at=now,
            )
        )

        # ── Return DTO (WITHOUT exposing the new token) ──
        return to_invitation_dto(saved)

    # Keep cancel_invitation as a deprecated alias.
    def cancel_invitation(
        self, cmd: CancelCollaborationInvitationCommand
    ) -> None:
        """Revoke a pending collaboration invitation. Deprecated: use revoke_invitation()."""
        self.revoke_invitation(cmd)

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
            CollaborationRemoved(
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
        collaborator.reactivate(inviter_id=cmd.actor_id)
        saved = self.collaborator_repo.save(collaborator)

        self.event_dispatcher.dispatch(
            CollaborationReactivated(
                event_id=saved.event_id,
                user_id=saved.user_id,
                role=saved.role.value,
                invited_by_id=saved.invited_by_id,
                collaboration_id=saved.id,
                occurred_at=now,
            )
        )
        return to_collaborator_dto(saved)
