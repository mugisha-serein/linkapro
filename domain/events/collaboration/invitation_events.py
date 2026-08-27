"""Domain events raised by the CollaboratorInvitation aggregate.

All events are immutable (@dataclass(frozen=True)) and represent
real domain state changes.  No events are generated for idempotent
operations that don't change state.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class CollaborationInvitationSent:
    """Raised when a new collaboration invitation is created (PENDING).

    Only dispatched for NEW invitations, not for resends.
    Resends use InvitationResent.
    """

    event_id: uuid.UUID
    invitee_id: uuid.UUID
    role: str
    invited_by_id: uuid.UUID
    invitation_id: uuid.UUID
    occurred_at: datetime


@dataclass(frozen=True)
class CollaborationInvitationAccepted:
    """Raised when a collaboration invitation transitions to ACCEPTED.

    Only dispatched on the FIRST acceptance (not idempotent re-accepts).
    The application layer also dispatches CollaborationActivated when
    a new collaboration is created.
    """

    event_id: uuid.UUID
    invitee_id: uuid.UUID
    role: str
    invitation_id: uuid.UUID
    occurred_at: datetime


@dataclass(frozen=True)
class CollaborationInvitationDeclined:
    """Raised when a collaboration invitation transitions to DECLINED."""

    event_id: uuid.UUID
    invitee_id: uuid.UUID
    invitation_id: uuid.UUID
    occurred_at: datetime


@dataclass(frozen=True)
class CollaborationInvitationRevoked:
    """Raised when a collaboration invitation transitions to REVOKED."""

    event_id: uuid.UUID
    invitee_id: uuid.UUID
    invitation_id: uuid.UUID
    revoked_by_id: uuid.UUID
    occurred_at: datetime


@dataclass(frozen=True)
class CollaborationInvitationExpired:
    """Raised when a collaboration invitation transitions to EXPIRED.

    Dispatched by the background expiration task when an invitation
    passes its expires_at time.
    """

    event_id: uuid.UUID
    invitee_id: uuid.UUID
    invitation_id: uuid.UUID
    occurred_at: datetime


@dataclass(frozen=True)
class CollaborationInvitationResent:
    """Raised when a pending invitation is resent (new token + reset expiry).

    Only dispatched for resends, not for new invitations.
    New invitations use CollaborationInvitationSent.
    """

    event_id: uuid.UUID
    invitee_id: uuid.UUID
    role: str
    invited_by_id: uuid.UUID
    invitation_id: uuid.UUID
    occurred_at: datetime
