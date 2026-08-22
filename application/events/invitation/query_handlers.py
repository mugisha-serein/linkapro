"""Invitation query handlers for the event planning application layer."""

import uuid

from application.events.invitation.dtos import InvitationDTO
from application.events.invitation.mappers import to_invitation_dto
from domain.events.invitation.interfaces import InvitationRepository


class InvitationQueryHandlers:
    def __init__(self, invitation_repo: InvitationRepository):
        self.invitation_repo = invitation_repo

    def get_invitation_by_guest(self, guest_id: uuid.UUID) -> InvitationDTO | None:
        invitation = self.invitation_repo.get_by_guest(guest_id)
        if not invitation:
            return None
        return to_invitation_dto(invitation)

    def list_invitations_by_event(self, event_id: uuid.UUID) -> list[InvitationDTO]:
        invitations = self.invitation_repo.list_by_event(event_id)
        return [to_invitation_dto(inv) for inv in invitations]
