"""Username value object — an optional, mutable login identifier."""

import re
from dataclasses import dataclass


class InvalidUsernameError(ValueError):
    """Raised when a username does not satisfy the format rules."""


# 3–30 chars, lowercase alphanumeric runs joined by a single dot/underscore/
# hyphen. No leading/trailing/consecutive separators, so `_alice`, `alice_`,
# `a__b`, and `a-` are all rejected.
_USERNAME_RE = re.compile(r"^[a-z0-9]+(?:[._-][a-z0-9]+)*$")


@dataclass(frozen=True)
class Username:
    """Validated username value object.

    The username is an *optional* second login identifier, never the identity
    key — ``User.id`` (the immutable UUID) is. It is mutable (see
    ``Identity.set_username``), and its uniqueness is a persistence concern,
    not a value-object one.
    """

    value: str

    def __post_init__(self) -> None:
        normalized = self.value.strip().lower()
        object.__setattr__(self, "value", normalized)
        if not 3 <= len(normalized) <= 30:
            raise InvalidUsernameError("Username must be between 3 and 30 characters")
        if _USERNAME_RE.fullmatch(normalized) is None:
            raise InvalidUsernameError(
                "Username may contain lowercase letters, digits, dots, "
                "underscores and hyphens, and must not start or end with a "
                "separator"
            )

    def __str__(self) -> str:
        return self.value
