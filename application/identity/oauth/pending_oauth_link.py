"""Deferred Google auto-link awaiting the account owner's password confirmation.

When a Google identity is brand-new but the matching account already has a
password, the OAuth callback must not auto-link on the strength of a verified
provider email alone. The already-exchanged (single-use) Google tokens are
persisted as an encrypted, cache-backed ``PendingOAuthLink`` keyed by a random
grant; the account owner later proves the password and the link completes.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
import secrets

from application.identity.oauth.google_login_command import GoogleLoginCommand


PENDING_OAUTH_LINK_TTL_SECONDS = 600


@dataclass(frozen=True)
class PendingOAuthLink:
    grant: str = field(repr=False)
    command: GoogleLoginCommand = field(repr=False)
    created_at: datetime
    expires_at: datetime

    def remaining_ttl_seconds(self, *, now: datetime) -> int:
        return max(int((self.expires_at - now).total_seconds()), 1)


def issue_pending_oauth_link(
    *,
    command: GoogleLoginCommand,
    now: datetime,
) -> PendingOAuthLink:
    """Create a one-shot, short-lived grant for a deferred Google auto-link."""
    return PendingOAuthLink(
        grant=secrets.token_urlsafe(32),
        command=command,
        created_at=now,
        expires_at=now + timedelta(seconds=PENDING_OAUTH_LINK_TTL_SECONDS),
    )


__all__ = [
    "PENDING_OAUTH_LINK_TTL_SECONDS",
    "PendingOAuthLink",
    "issue_pending_oauth_link",
]
