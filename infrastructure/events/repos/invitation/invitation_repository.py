"""Invitation repository — Django ORM implementation."""

import uuid

from django.core.exceptions import ObjectDoesNotExist

from domain.events.invitation.entity import GuestInvitation
from domain.events.invitation.interfaces import (
    InvitationRepository as IInvitationRepository,
)
from domain.events.invitation.value_objects import InvitationStatus, RsvpResponse
from infrastructure.events.models import GuestInvitation as DjangoInvitation


class InvitationRepository(IInvitationRepository):
    def get_by_id(self, invitation_id: uuid.UUID) -> GuestInvitation | None:
        try:
            obj = DjangoInvitation.objects.select_related(
                "guest", "guest__event", "guest__event__planner"
            ).get(id=invitation_id)
            return self._to_domain(obj)
        except ObjectDoesNotExist:
            return None

    def get_by_guest(self, guest_id: uuid.UUID) -> GuestInvitation | None:
        try:
            obj = DjangoInvitation.objects.select_related(
                "guest", "guest__event", "guest__event__planner"
            ).get(guest_id=guest_id)
            return self._to_domain(obj)
        except ObjectDoesNotExist:
            return None

    def get_by_token(self, rsvp_token: str) -> GuestInvitation | None:
        """Look up invitation by RSVP token.

        Token uniqueness is enforced by the domain layer's token generation
        (secrets.token_urlsafe with 48 bytes = 64 URL-safe characters).
        The DB column should have a unique constraint — verify via migration.
        """
        try:
            obj = DjangoInvitation.objects.select_related(
                "guest", "guest__event", "guest__event__planner"
            ).get(rsvp_token=rsvp_token)
            return self._to_domain(obj)
        except ObjectDoesNotExist:
            return None

    def list_by_event(self, event_id: uuid.UUID) -> list[GuestInvitation]:
        objs = DjangoInvitation.objects.select_related(
            "guest", "guest__event", "guest__event__planner"
        ).filter(guest__event_id=event_id)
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
        # Persist RSVP response and token expiry — these fields must
        # survive reload for the RSVP flow to work end-to-end.
        obj.rsvp_response = invitation.rsvp_response.value
        obj.token_expires_at = invitation.token_expires_at
        obj.save()
        return self._to_domain(obj)

    def _to_domain(self, model: DjangoInvitation) -> GuestInvitation:
        # Resolve guest email — handle both encrypted and plaintext.
        guest_email = ""
        guest_name = ""
        event_name = ""
        event_date = None
        event_venue = "TBD"
        planner_id = ""

        if hasattr(model, "guest") and model.guest is not None:
            guest_name = model.guest.full_name
            # Guest email may be encrypted — use the plaintext column
            # (the GuestEntryRepository keeps it in sync).
            guest_email = model.guest.email or ""
            if hasattr(model.guest, "event") and model.guest.event is not None:
                event_name = model.guest.event.name
                event_date = model.guest.event.event_date
                event_venue = model.guest.event.venue or "TBD"
                planner_id = str(model.guest.event.planner_id)

        # Hydrate rsvp_response — handle pre-migration rows gracefully.
        rsvp_response = RsvpResponse.PENDING
        raw_rsvp = getattr(model, "rsvp_response", None)
        if raw_rsvp:
            try:
                rsvp_response = RsvpResponse(raw_rsvp)
            except ValueError:
                rsvp_response = RsvpResponse.PENDING

        # Hydrate token_expires_at — handle pre-migration rows gracefully.
        token_expires_at = getattr(model, "token_expires_at", None)

        return GuestInvitation(
            id=model.id,
            guest_id=model.guest_id,
            event_id=model.guest.event_id if model.guest else uuid.uuid4(),
            guest_email=guest_email,
            guest_name=guest_name,
            event_name=event_name,
            event_date=event_date,
            event_venue=event_venue,
            planner_name=planner_id,
            status=InvitationStatus(model.status),
            rsvp_token=model.rsvp_token,
            rsvp_response=rsvp_response,
            sent_at=model.sent_at,
            opened_at=model.opened_at,
            reminder_count=model.reminder_count,
            max_reminders=model.max_reminders,
            last_reminder_at=model.last_reminder_at,
            token_expires_at=token_expires_at,
            created_at=model.created_at,
            updated_at=model.updated_at,
        )
