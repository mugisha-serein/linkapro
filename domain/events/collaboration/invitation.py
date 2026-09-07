"""CollaboratorInvitation entity — a pending request to establish a collaboration.

An invitation is NOT a collaboration.  A PENDING invitation does NOT grant
event access.  Only an accepted/active collaboration (EventCollaborator with
is_active=True) grants co-planner access.

Lifecycle:  PENDING → ACCEPTED | DECLINED | EXPIRED | REVOKED

Status is a closed enum (InvitationStatus) — arbitrary client-supplied
status values are never accepted.
"""

import hashlib
import secrets
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from domain.events.collaboration.errors import (
    CannotInviteOwner,
    CannotInviteSelf,
    InvalidCollaborator,
)
from domain.events.collaboration.value_objects import (
    CollaboratorRole,
    InvitationStatus,
)
from domain.events.shared.utils import utc_now


# ── Constants ──────────────────────────────────────────────────────

_TOKEN_LENGTH_BYTES = 32  # secrets.token_urlsafe(32) → 43 URL-safe chars
_DEFAULT_INVITATION_EXPIRY = timedelta(days=7)

# ── Token hashing ─────────────────────────────────────────────────
# Tokens are stored as SHA-256 hex digests (64 hex chars).
# The plaintext token is only ever returned ONCE at generation time.
#
# This follows the project convention (password_reset_token_hash, MFA
# recovery codes, verification codes) of hashing security credentials
# before persistence.
#
# The pepper is a secret string injected from the outer layer
# (infrastructure/interface).  The domain must NEVER import Django
# settings or any framework to obtain it.


def hash_token(token: str, pepper: str) -> str:
    """Return the peppered SHA-256 hex digest of a token.

    This is a ONE-WAY function — the plaintext cannot be recovered.
    The digest is exactly 64 hex characters.

    Parameters
    ----------
    token:
        The plaintext token to hash.
    pepper:
        A secret pepper string, typically loaded from Django settings
        by the infrastructure layer.  Must NOT be empty.
    """
    if not pepper:
        raise ValueError(
            "Token pepper must not be empty. "
            "The infrastructure layer must provide a configured pepper."
        )
    return hashlib.sha256((pepper + token).encode("utf-8")).hexdigest()

# ── State machine ──────────────────────────────────────────────────
#
# Valid lifecycle:
#
#   PENDING
#   ├── ACCEPTED
#   ├── DECLINED
#   ├── EXPIRED
#   └── REVOKED
#
# All terminal states (ACCEPTED, DECLINED, EXPIRED, REVOKED) are immutable.
# No transitions are allowed out of any terminal state.
#
# Only these transitions are valid:
#   PENDING → ACCEPTED   (invitee accepts)
#   PENDING → DECLINED   (invitee declines)
#   PENDING → EXPIRED    (time-based, auto-detected)
#   PENDING → REVOKED    (inviter retracts)

VALID_TRANSITIONS: dict[InvitationStatus, frozenset[InvitationStatus]] = {
    InvitationStatus.PENDING: frozenset({
        InvitationStatus.ACCEPTED,
        InvitationStatus.DECLINED,
        InvitationStatus.EXPIRED,
        InvitationStatus.REVOKED,
    }),
    # All terminal states — no outgoing transitions.
    InvitationStatus.ACCEPTED: frozenset(),
    InvitationStatus.DECLINED: frozenset(),
    InvitationStatus.EXPIRED: frozenset(),
    InvitationStatus.REVOKED: frozenset(),
}


def can_transition(from_status: InvitationStatus, to_status: InvitationStatus) -> bool:
    """Return True if the given transition is valid."""
    return to_status in VALID_TRANSITIONS.get(from_status, frozenset())


def _generate_token() -> str:
    """Generate a URL-safe token for invitation acceptance."""
    return secrets.token_urlsafe(_TOKEN_LENGTH_BYTES)


def _invalidated_token() -> str:
    """Generate a unique placeholder for invalidated tokens.

    The DB token column has a unique constraint, so we cannot set
    multiple rows to the same empty string.  Instead we generate a
    unique placeholder that will never collide and will never be
    accepted as a valid token by ``validate_token()``.
    """
    return f"inv-{uuid.uuid4().hex}"


class InvitationAlreadyAccepted(Exception):
    """Raised when attempting to accept an already-accepted invitation."""


class InvitationAlreadyDeclined(Exception):
    """Raised when attempting to decline an already-declined invitation."""


class InvitationExpired(Exception):
    """Raised when attempting to act on an expired invitation."""


class InvitationRevoked(Exception):
    """Raised when attempting to act on a revoked invitation."""


class InvitationNotFound(Exception):
    """Raised when an invitation cannot be found."""


class DuplicateInvitationPending(Exception):
    """Raised when a pending invitation already exists for this user/event."""


@dataclass
class CollaboratorInvitation:
    """A request to establish a collaboration relationship.

    This is NOT a collaboration.  It does NOT grant event access.
    Only after acceptance does it become an active Collaboration.

    Status is constrained to the ``InvitationStatus`` enum — the entity
    never accepts arbitrary string values for status.
    """

    id: uuid.UUID
    event_id: uuid.UUID
    inviter_id: uuid.UUID
    invitee_id: uuid.UUID
    role: CollaboratorRole
    vendor_profile_id: uuid.UUID | None = None

    status: InvitationStatus = InvitationStatus.PENDING
    token: str = field(default_factory=_generate_token)

    expires_at: datetime | None = None
    accepted_at: datetime | None = None
    declined_at: datetime | None = None
    revoked_at: datetime | None = None

    created_at: datetime = field(default_factory=utc_now)
    updated_at: datetime = field(default_factory=utc_now)

    def __post_init__(self) -> None:
        self._validate_role(self.role)
        self._validate_status(self.status)
        # Default expiry if not set
        if self.expires_at is None and self.status == InvitationStatus.PENDING:
            self.expires_at = utc_now() + _DEFAULT_INVITATION_EXPIRY
        # _token_is_hashed is set by the repository when loading from DB.
        # When True, validate_token() must hash the provided token before
        # comparing.  When False (default, freshly constructed), the token
        # field contains plaintext.
        if not hasattr(self, "_token_is_hashed"):
            object.__setattr__(self, "_token_is_hashed", False)
        # _hash_pepper is injected by the repository when loading from DB.
        # It is required when _token_is_hashed is True.
        if not hasattr(self, "_hash_pepper"):
            object.__setattr__(self, "_hash_pepper", None)
        object.__setattr__(self, "_constructed", True)

    # ── Business rules ──────────────────────────────────────────────

    def accept(self) -> None:
        """Accept this invitation.

        Only allowed for PENDING, non-expired invitations.
        Does NOT create the collaboration — that is the application layer's job.

        Token is INVALIDATED on acceptance — the token can no longer
        be used after this point.

        Validates:
          1. Status must be PENDING (terminal states reject all transitions)
          2. Invitation must not have expired by time
        """
        # Guard: terminal states reject all transitions.
        if not can_transition(self.status, InvitationStatus.ACCEPTED):
            if self.status == InvitationStatus.ACCEPTED:
                raise InvitationAlreadyAccepted(
                    "This invitation has already been accepted."
                )
            if self.status in (InvitationStatus.DECLINED, InvitationStatus.REVOKED):
                raise InvitationAlreadyDeclined(
                    f"Cannot accept a '{self.status.value}' invitation."
                )
            if self.status == InvitationStatus.EXPIRED:
                raise InvitationExpired("This invitation has expired.")
            raise InvitationExpired(
                f"Cannot accept a '{self.status.value}' invitation."
            )
        # Guard: time-based expiry.
        if self.is_expired():
            object.__setattr__(self, "status", InvitationStatus.EXPIRED)
            object.__setattr__(self, "updated_at", utc_now())
            raise InvitationExpired("This invitation has expired.")
        now = utc_now()
        # Invalidate token — cannot be reused after acceptance.
        object.__setattr__(self, "token", _invalidated_token())
        object.__setattr__(self, "status", InvitationStatus.ACCEPTED)
        object.__setattr__(self, "accepted_at", now)
        object.__setattr__(self, "updated_at", now)

    def decline(self) -> None:
        """Decline this invitation.

        Only allowed for PENDING invitations.
        Token is INVALIDATED on decline.

        Validates:
          1. Status must be PENDING (terminal states reject all transitions)
          2. Invitation must not have expired by time
        """
        if not can_transition(self.status, InvitationStatus.DECLINED):
            if self.status == InvitationStatus.DECLINED:
                raise InvitationAlreadyDeclined(
                    "This invitation has already been declined."
                )
            if self.status == InvitationStatus.ACCEPTED:
                raise InvitationAlreadyAccepted(
                    "Cannot decline an accepted invitation."
                )
            raise InvitationExpired(
                f"Cannot decline a '{self.status.value}' invitation."
            )
        # Guard: time-based expiry.
        if self.is_expired():
            object.__setattr__(self, "status", InvitationStatus.EXPIRED)
            object.__setattr__(self, "updated_at", utc_now())
            raise InvitationExpired("This invitation has expired.")
        now = utc_now()
        # Invalidate token — cannot be reused after decline.
        object.__setattr__(self, "token", _invalidated_token())
        object.__setattr__(self, "status", InvitationStatus.DECLINED)
        object.__setattr__(self, "declined_at", now)
        object.__setattr__(self, "updated_at", now)

    def expire(self) -> None:
        """Mark this invitation as EXPIRED (background expiration).

        Only allowed for PENDING invitations that have passed their
        expires_at time.  This method is called by the background
        Celery task, not by user-facing commands.
        Token is INVALIDATED on expiry.

        Validates:
          1. Status must be PENDING
          2. Invitation must actually be past expiry
        """
        if not can_transition(self.status, InvitationStatus.EXPIRED):
            # Already terminal — nothing to do.
            return
        if not self.is_expired():
            raise InvitationExpired(
                "Cannot expire an invitation that has not yet passed its expiry time."
            )
        now = utc_now()
        # Invalidate token — cannot be used after expiry.
        object.__setattr__(self, "token", _invalidated_token())
        object.__setattr__(self, "status", InvitationStatus.EXPIRED)
        object.__setattr__(self, "updated_at", now)

    def revoke(self) -> None:
        """Revoke this invitation (inviter retracts).

        Only allowed for PENDING invitations.
        Token is INVALIDATED on revocation.

        Validates:
          1. Status must be PENDING (terminal states reject all transitions)
          2. Invitation must not have expired by time
        """
        if not can_transition(self.status, InvitationStatus.REVOKED):
            raise InvitationExpired(
                f"Cannot revoke a '{self.status.value}' invitation."
            )
        # Guard: time-based expiry.
        if self.is_expired():
            object.__setattr__(self, "status", InvitationStatus.EXPIRED)
            object.__setattr__(self, "updated_at", utc_now())
            raise InvitationExpired("This invitation has expired.")
        now = utc_now()
        # Invalidate token — cannot be reused after revocation.
        object.__setattr__(self, "token", _invalidated_token())
        object.__setattr__(self, "status", InvitationStatus.REVOKED)
        object.__setattr__(self, "revoked_at", now)
        object.__setattr__(self, "updated_at", now)

    def resend(self) -> str:
        """Resend this invitation: invalidate old token, generate new, reset expiry.

        Only allowed for PENDING invitations.  This does NOT change the
        invitation status — it remains PENDING.  The old token is
        invalidated and a new cryptographically secure token is generated.

        The repository layer hashes the token before persistence.  The
        entity works with plaintext internally.

        Security invariants:
          - New token is generated via secrets.token_urlsafe (CSPRNG)
          - Previous token is completely replaced (no simultaneous valid tokens)
          - Only the HASH is stored in DB — plaintext is never persisted
          - Token is never logged or exposed in API responses
          - Expiry is reset to the default window

        Returns:
            The new plaintext token (to be sent to the invitee exactly once).
        """
        if self.status != InvitationStatus.PENDING:
            raise InvitationExpired(
                f"Cannot resend a '{self.status.value}' invitation. "
                "Only PENDING invitations can be resent."
            )
        now = utc_now()
        # Generate new plaintext token.
        plaintext = _generate_token()
        object.__setattr__(self, "token", plaintext)
        object.__setattr__(self, "_token_is_hashed", False)
        # Reset expiry to default window from now.
        object.__setattr__(self, "expires_at", now + _DEFAULT_INVITATION_EXPIRY)
        object.__setattr__(self, "updated_at", now)
        return plaintext

    # Keep cancel() as a deprecated alias for revoke() to ease migration.
    def cancel(self) -> None:
        """Revoke this invitation (inviter retracts). Deprecated: use revoke()."""
        self.revoke()

    def is_expired(self) -> bool:
        """Check if the invitation has passed its expiry time."""
        if self.expires_at is None:
            return False
        return utc_now() > self.expires_at

    def validate_token(self, token: str) -> None:
        """Validate that the provided plaintext token matches.

        The entity works with plaintext tokens internally.  The repository
        hashes the token before persistence, so stored DB values are
        SHA-256 hex digests.  When the entity is loaded from the
        repository, ``_token_is_hashed`` is set to True and
        ``_hash_pepper`` is injected so we can hash the provided token
        before comparing.

        When the entity is freshly constructed (before first save),
        ``_token_is_hashed`` is False and the token field contains
        plaintext — we compare directly.

        Rejects:
          - Empty tokens
          - Tokens shorter than 20 chars (anti-forgery)
          - Tokens that don't match
          - Already-invalidated tokens (empty string)
        """
        if not token:
            raise InvalidCollaborator("Invitation token is required.")
        if len(token) < 20:
            raise InvalidCollaborator("Invitation token is too short — possible forgery.")
        # If the token has been invalidated, reject immediately.
        # Invalidated tokens are either empty or start with 'inv-' (unique
        # placeholder to satisfy the DB unique constraint).
        if not self.token or self.token.startswith("inv-"):
            raise InvalidCollaborator("Invitation token has been invalidated.")
        # If stored token is hashed (loaded from DB), hash the provided
        # token before comparing.  Otherwise compare plaintext directly.
        if self._token_is_hashed:
            if not self._hash_pepper:
                raise InvalidCollaborator(
                    "Token pepper not configured. "
                    "The infrastructure layer must inject _hash_pepper."
                )
            provided_hash = hash_token(token, self._hash_pepper)
            if secrets.compare_digest(provided_hash, self.token) is False:
                raise InvalidCollaborator("Invitation token does not match.")
        else:
            # Freshly constructed entity — token is plaintext.
            if secrets.compare_digest(token, self.token) is False:
                raise InvalidCollaborator("Invitation token does not match.")

    # ── Validators ───────────────────────────────────────────────────

    @staticmethod
    def validate_cannot_invite_self(
        invitee_id: uuid.UUID, inviter_id: uuid.UUID
    ) -> None:
        """Raise if the inviter is trying to invite themselves."""
        if invitee_id == inviter_id:
            raise CannotInviteSelf("You cannot invite yourself as a collaborator.")

    @staticmethod
    def validate_cannot_invite_owner(
        invitee_id: uuid.UUID, owner_id: uuid.UUID
    ) -> None:
        """Raise if trying to invite the event owner."""
        if invitee_id == owner_id:
            raise CannotInviteOwner("This user is already the event owner.")

    @staticmethod
    def _validate_role(role: CollaboratorRole) -> None:
        if not isinstance(role, CollaboratorRole):
            raise InvalidCollaborator(f"Invalid collaborator role: {role}")

    @staticmethod
    def _validate_status(status: InvitationStatus) -> None:
        if not isinstance(status, InvitationStatus):
            raise InvalidCollaborator(
                f"Invalid invitation status: {status!r}. "
                f"Must be a valid InvitationStatus enum value."
            )
