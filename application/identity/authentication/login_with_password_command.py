"""Command for password login."""

from dataclasses import dataclass, field

from domain.identity.credentials import Email, PlainPassword


@dataclass(frozen=True)
class LoginUserCommand:
    email: Email
    plain_password: PlainPassword = field(repr=False)
    # Optional request context attached to security/audit records on failure
    # (and lockout). None keeps the command usable from non-HTTP callers.
    ip_address: str | None = None
    user_agent: str | None = None
    device_label: str | None = None


__all__ = ["LoginUserCommand"]
