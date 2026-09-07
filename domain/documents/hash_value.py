"""SHA-256 hash value object — framework-independent integrity primitive.

The Domain receives a *validated* hash.  Infrastructure computes the
actual SHA-256 from file bytes.
"""

from __future__ import annotations

import re

_HEX_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


class SHA256Hash:
    """Immutable SHA-256 digest represented as 64 lowercase hex characters.

    Construction always validates.  An invalid value raises ValueError.
    """

    __slots__ = ("_value",)

    def __init__(self, value: str) -> None:
        if not isinstance(value, str):
            raise TypeError("SHA-256 hash must be a string")
        normalised = value.strip().lower()
        if not _HEX_SHA256_RE.match(normalised):
            raise ValueError(
                "SHA-256 hash must be exactly 64 lowercase hexadecimal characters"
            )
        object.__setattr__(self, "_value", normalised)

    # ── Immutable accessors ────────────────────────────────────────
    @property
    def value(self) -> str:
        return self._value

    def __str__(self) -> str:
        return self._value

    def __repr__(self) -> str:
        return f"SHA256Hash({self._value[:12]}…)"

    def __eq__(self, other: object) -> bool:
        if isinstance(other, SHA256Hash):
            return self._value == other._value
        return NotImplemented

    def __hash__(self) -> int:
        return hash(self._value)

    def __setattr__(self, name: str, value: object) -> None:
        raise AttributeError("SHA256Hash is immutable")
