"""Invitation repository — Django ORM implementation."""

import uuid

from django.core.exceptions import ObjectDoesNotExist

from domain.events.invitation.entity import GuestInvitation
from domain.events.invitation.interfaces import (
    InvitationRepository as IInvitationRepository,
)
from domain.events.invitation.value_objects import InvitationStatus, RsvpResponse
from interface.events.models import GuestInvitation as DjangoInvitation


class InvitationRepository(IInvitationRepository):
    def get_by_id(self, invitation_id: uuid.UUID) -> GuestInvitation | None:
        try:
            obj = DjangoInvitation.objects.get(id=invitation_id)
            return self._to_domain(obj)
        except ObjectDoesNotExist:
            return None

    def get_by_guest(self, guest_id: uuid.UUID) -> GuestInvitation | None:
        try:
            obj = DjangoInvitation.objects.get(guest_id=guest_id)
            return self._to_domain(obj)
        except ObjectDoesNotExist:
            return None

    def get_by_token(self, rsvp_token: str) -> GuestInvitation | None:
        try:
            obj = DjangoInvitation.objects.get(rsvp_token=rsvp_token)
            return self._to_domain(obj)
        except ObjectDoesNotExist:
            return None

    def list_by_event(self, event_id: uuid.UUID) -> list[GuestInvitation]:
        objs = DjangoInvitation.objects.filter(guest__event_id=event_id)
        return [self._to_domain(obj) for obj in objs]

    def save(self, invitation: GuestInvitation) -> GuestInvitation:
        try:
            obj = DjangoInvitation.objects.get(id=invitation.id)
        except DjangoInvitation.DoesNotExist:
            obj = DjangoInvitation(id=invitation.id)

        obj.guest_id = invitation.guest_id
        obj.status = invitation.status.value
        obj.rsvp_token = invitation.rsvp_token
        obj.sent_at = invitation.sent_at
        obj.delivered_at = None
        obj.last_reminder_at = invitation.last_reminder_at
        obj.reminder_count = invitation.reminder_count
        obj.max_reminders = invitation.max_reminders
        obj.opened_at = invitation.opened_at
        obj.save()
        return self._to_domain(obj)

    def _to_domain(self, model: DjangoInvitation) -> GuestInvitation:
        return GuestInvitation(
            id=model.id,
            guest_id=model.guest_id,
            event_id=model.guest.event_id,
            guest_email=model.guest.email or "",
            guest_name=model.guest.full_name,
            event_name=model.guest.event.name,
            event_date=model.guest.event.event_date,
            event_venue=model.guest.event.venue or "TBD",
            planner_name=str(model.guest.event.planner_id),
            status=InvitationStatus(model.status),
            rsvp_token=model.rsvp_token,
            rsvp_response=RsvpResponse.PENDING,
            sent_at=model.sent_at,
            opened_at=model.opened_at,
            reminder_count=model.reminder_count,
            max_reminders=model.max_reminders,
            last_reminder_at=model.last_reminder_at,
            created_at=model.created_at,
            updated_at=model.updated_at,
        )
