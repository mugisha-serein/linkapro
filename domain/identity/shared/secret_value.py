"""Sensitive string value object helpers."""

import hashlib
from dataclasses import dataclass, field


def _contains_control_character(value: str) -> bool:
    return any(ord(character) < 32 or ord(character) == 127 for character in value)


def _fingerprint_secret(value: str) -> str:
    digest = hashlib.sha256(value.encode("utf-8")).hexdigest()
    return f"sha256:{digest[:12]}"


@dataclass(frozen=True)
class SecretValue:
    """Sensitive string value that is safe by default in logs and reprs.

    The base class deliberately exposes NO reveal accessor (T5): each
    subclass must define exactly one purpose-named accessor (e.g.
    ``reveal_for_provider_sync``) so the reveal path is explicit and there is
    no generic alias that could be misused in logs or serialization.
    """

    value: str = field(repr=False)

    def __post_init__(self) -> None:
        if not self.value or not self.value.strip():
            raise ValueError("Secret value cannot be empty")
        if _contains_control_character(self.value):
            raise ValueError("Secret value contains unsafe control characters")

    def fingerprint(self) -> str:
        return _fingerprint_secret(self.value)

    def __str__(self) -> str:
        return "******"

    def __repr__(self) -> str:
        return f"{self.__class__.__name__}(value='******')"
