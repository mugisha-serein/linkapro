"""Domain service for webhook payload decryption policy."""

from dataclasses import dataclass


@dataclass(frozen=True)
class DecryptionResult:
    success: bool
    decrypted_data: dict | None = None
    error: str | None = None
