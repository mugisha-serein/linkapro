"""Security reason value object."""

from dataclasses import dataclass
from typing import ClassVar


class InvalidSecurityReasonError(ValueError):
    pass


@dataclass(frozen=True)
class SecurityReason:
    """Human-readable security context that must not carry secrets."""

    value: str

    # Fail-closed blacklist: any reason mentioning a secret-adjacent fragment is
    # rejected rather than risked in audit logs/events. This is deliberately a
    # blacklist (not an allowlist) because admin reasons are free text; a false
    # positive only forces a rephrase, which is the safe direction. Public (not
    # underscore-prefixed) because the event-outbox payload-key guard reuses it
    # as a shared contract, keeping the rule to a single source of truth.
    FORBIDDEN_FRAGMENTS: ClassVar[tuple[str, ...]] = (
        "password",
        "passphrase",
        "token",
        "secret",
        "credential",
        "totp",
        "otp",
        "2fa",
        "refresh",
        "recovery",
        "backup",
        "grant",
    )

    def __post_init__(self) -> None:
        normalized = self.value.strip()
        if not normalized:
            raise InvalidSecurityReasonError("Security reason cannot be empty")
        lowered = normalized.lower()
        if any(fragment in lowered for fragment in self.FORBIDDEN_FRAGMENTS):
            raise InvalidSecurityReasonError(
                "Security reason cannot contain secret-like text"
            )
        object.__setattr__(self, "value", normalized)

    def __str__(self) -> str:
        return self.value
