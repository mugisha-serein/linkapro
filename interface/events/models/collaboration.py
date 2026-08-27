"""Collaboration invitation model — tracks pending invitations to collaborate.

An invitation is NOT a collaboration.  A PENDING invitation does NOT grant
event access.  Only an accepted/active EventCollaborator grants co-planner access.

Lifecycle:  PENDING → ACCEPTED | DECLINED | EXPIRED | REVOKED

Status is a closed enum — arbitrary client-supplied values are never accepted.
"""

import uuid

from django.db import models
from django.utils import timezone

from interface.events.models.event import Event
from interface.identity.models import User


class CollaboratorInvitation(models.Model):
    """A pending request to establish a collaboration relationship.

    Lifecycle:  PENDING → ACCEPTED | DECLINED | EXPIRED | REVOKED

    Status is constrained to the Status TextChoices — the model layer
    never accepts arbitrary string values.
    """

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        ACCEPTED = "accepted", "Accepted"
        DECLINED = "declined", "Declined"
        EXPIRED = "expired", "Expired"
        REVOKED = "revoked", "Revoked"

    class Role(models.TextChoices):
        CO_PLANNER = "co_planner", "Co-planner"
        VENDOR = "vendor", "Vendor (read-only)"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    event = models.ForeignKey(
        Event, on_delete=models.CASCADE, related_name="collaborator_invitations"
    )
    inviter = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="sent_collaboration_invitations"
    )
    invitee = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="received_collaboration_invitations"
    )
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.CO_PLANNER)
    vendor_profile = models.ForeignKey(
        "vendors.VendorProfile",
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="collaboration_invitations",
    )

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )
    token = models.CharField(
        max_length=64,
        unique=True,
        db_index=True,
        help_text="Token for acceptance link.",
    )

    expires_at = models.DateTimeField(null=True, blank=True)
    accepted_at = models.DateTimeField(null=True, blank=True)
    declined_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(
        null=True, blank=True,
        help_text="When the invitation was revoked by the inviter.",
    )

    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["event", "invitee"],
                name="unique_pending_collab_invitation",
                condition=models.Q(status="pending"),
            ),
            models.CheckConstraint(
                condition=models.Q(role__in=["co_planner", "vendor"]),
                name="valid_invitation_role",
            ),
            models.CheckConstraint(
                condition=models.Q(status__in=["pending", "accepted", "declined", "expired", "revoked"]),
                name="valid_invitation_status",
            ),
        ]
        indexes = [
            models.Index(fields=["event", "status"]),
            models.Index(fields=["invitee", "status"]),
            models.Index(fields=["token"]),
            models.Index(fields=["event", "inviter_id"]),
        ]

    def __str__(self):
        return f"Collab invitation: {self.invitee.email} → {self.event.name} ({self.status})"
