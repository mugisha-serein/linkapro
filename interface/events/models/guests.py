"""Guest models — GuestEntry, GuestInvitation."""

import uuid

from django.db import models
from django.utils import timezone

from interface.events.models.event import Event


class GuestEntry(models.Model):
    class RSVPStatus(models.TextChoices):
        PENDING = "pending"
        ACCEPTED = "accepted"
        DECLINED = "declined"
        MAYBE = "maybe"

    class DietaryRestriction(models.TextChoices):
        NONE = "none"
        VEGETARIAN = "vegetarian"
        VEGAN = "vegan"
        GLUTEN_FREE = "gluten_free"
        HALAL = "halal"
        KOSHER = "kosher"
        OTHER = "other"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="guests")
    full_name = models.CharField(max_length=200)
    # Plaintext fields — kept in sync by the repository for backward compat.
    # New writes go through envelope encryption; reads fall back to these
    # when the encrypted payload is absent (pre-migration rows).
    email = models.EmailField(blank=True, null=True)
    phone = models.CharField(max_length=30, blank=True, null=True)
    # Vault-backed envelope encryption fields.
    encrypted_email = models.JSONField(blank=True, null=True)
    encrypted_phone = models.JSONField(blank=True, null=True)
    dek_encrypted = models.BinaryField(blank=True, null=True)
    rsvp_status = models.CharField(
        max_length=20, choices=RSVPStatus.choices, default=RSVPStatus.PENDING
    )
    dietary_restrictions = models.JSONField(default=list)  # store list of strings
    plus_one = models.BooleanField(default=False)
    table_assignment = models.CharField(max_length=50, blank=True, null=True)
    notes = models.TextField(blank=True, null=True)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.full_name


class GuestInvitation(models.Model):
    """Tracks the invitation lifecycle for a guest.

    When a planner sends an RSVP invitation, a GuestInvitation record
    is created (or updated) to track delivery status, reminder cadence,
    and the public RSVP token the guest uses to respond.
    """

    class Status(models.TextChoices):
        NOT_SENT = "not_sent"
        QUEUED = "queued"
        SENT = "sent"
        DELIVERED = "delivered"
        BOUNCED = "bounced"
        REMINDER_SENT = "reminder_sent"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    guest = models.OneToOneField(
        GuestEntry, on_delete=models.CASCADE, related_name="invitation"
    )
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.NOT_SENT
    )
    rsvp_token = models.CharField(
        max_length=64,
        unique=True,
        db_index=True,
        help_text="Public token the guest uses to view and submit their RSVP.",
    )
    sent_at = models.DateTimeField(null=True, blank=True)
    delivered_at = models.DateTimeField(null=True, blank=True)
    last_reminder_at = models.DateTimeField(null=True, blank=True)
    reminder_count = models.PositiveIntegerField(default=0)
    max_reminders = models.PositiveIntegerField(
        default=3,
        help_text="Maximum number of reminders to send before stopping.",
    )
    opened_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text="When the guest first opened the RSVP link.",
    )
    rsvp_response = models.CharField(
        max_length=20,
        choices=[
            ("pending", "Pending"),
            ("accepted", "Accepted"),
            ("declined", "Declined"),
            ("maybe", "Maybe"),
        ],
        default="pending",
        help_text="Guest's RSVP response.",
    )
    token_expires_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text="When the RSVP token expires.",
    )
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["status"]),
            models.Index(fields=["rsvp_token"]),
        ]

    def __str__(self):
        return f"Invitation for {self.guest.full_name} ({self.status})"
