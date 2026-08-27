"""Commands for the collaboration application module.

Naming convention:
  - Commands mutate state (write operations)
  - Each command is a frozen dataclass with an actor_id field
  - Spec-aligned aliases are provided for backward compatibility
  - Handlers return DTOs, never domain entities to Interface

Command naming:
  - Spec:  AcceptInvitationCommand
  - Legacy: AcceptCollaborationInvitationCommand
  Both are equivalent — the spec name is preferred for new code.
"""

import uuid
from dataclasses import dataclass


# ── Invitation commands ─────────────────────────────────────────────


@dataclass(frozen=True)
class InviteCollaboratorCommand:
    """Create a pending invitation to collaborate.

    This does NOT create a collaboration — it creates an invitation.
    The collaboration is only created when the invitation is accepted.

    The ``role" field determines the invitation type:
      - "co_planner" → CreateCoPlannerInvitationCommand
      - "vendor" → CreateVendorInvitationCommand
    """

    event_id: uuid.UUID
    actor_id: uuid.UUID
    invitee_id: uuid.UUID
    role: str  # "co_planner" or "vendor"
    vendor_profile_id: uuid.UUID | None = None


@dataclass(frozen=True)
class AcceptCollaborationInvitationCommand:
    """Accept a pending collaboration invitation.

    The invitee accepts the invitation, which creates the active collaboration.
    """

    event_id: uuid.UUID
    actor_id: uuid.UUID  # must be the invitee
    invitation_id: uuid.UUID


@dataclass(frozen=True)
class DeclineCollaborationInvitationCommand:
    """Decline a pending collaboration invitation."""

    event_id: uuid.UUID
    actor_id: uuid.UUID  # must be the invitee
    invitation_id: uuid.UUID


@dataclass(frozen=True)
class CancelCollaborationInvitationCommand:
    """Cancel/revoke a pending collaboration invitation (inviter retracts)."""

    event_id: uuid.UUID
    actor_id: uuid.UUID  # must be the inviter/owner
    invitation_id: uuid.UUID


@dataclass(frozen=True)
class ResendInvitationCommand:
    """Resend a pending collaboration invitation.

    Invalidates the previous token, generates a new cryptographically
    secure token, and resets the expiration window.
    """

    event_id: uuid.UUID
    actor_id: uuid.UUID  # must be the inviter/owner
    invitation_id: uuid.UUID


# ── Spec-aligned command aliases ────────────────────────────────────
# These match the spec naming convention.  They are type aliases —
# the underlying dataclass is the same.  New code should use the
# spec-aligned names; legacy code can continue using the old names.

AcceptInvitationCommand = AcceptCollaborationInvitationCommand
"""Spec alias for AcceptCollaborationInvitationCommand."""

DeclineInvitationCommand = DeclineCollaborationInvitationCommand
"""Spec alias for DeclineCollaborationInvitationCommand."""

RevokeInvitationCommand = CancelCollaborationInvitationCommand
"""Spec alias for CancelCollaborationInvitationCommand."""

CreateCoPlannerInvitationCommand = InviteCollaboratorCommand
"""Spec alias — role is determined by the operation ("co_planner")."""

CreateVendorInvitationCommand = InviteCollaboratorCommand
"""Spec alias — role is determined by the operation ("vendor")."""


# ── Collaboration commands ──────────────────────────────────────────


@dataclass(frozen=True)
class RemoveCollaboratorCommand:
    event_id: uuid.UUID
    actor_id: uuid.UUID
    collaborator_id: uuid.UUID


@dataclass(frozen=True)
class ChangeCollaboratorRoleCommand:
    event_id: uuid.UUID
    actor_id: uuid.UUID
    collaborator_id: uuid.UUID
    new_role: str


@dataclass(frozen=True)
class ReactivateCollaboratorCommand:
    event_id: uuid.UUID
    actor_id: uuid.UUID
    collaborator_id: uuid.UUID
