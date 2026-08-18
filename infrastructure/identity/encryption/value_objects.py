"""Value objects for the identity encryption stack."""

from dataclasses import dataclass


@dataclass(frozen=True)
class EncryptedField:
    """Carrier for encrypted field components. Pure value object."""

    ciphertext: bytes
    iv: bytes
    tag: bytes
    dek_encrypted: bytes

    def __post_init__(self):
        # Basic validation to ensure bytes
        for field_name in ["ciphertext", "iv", "tag", "dek_encrypted"]:
            value = getattr(self, field_name)
            if not isinstance(value, bytes):
                raise ValueError(f"{field_name} must be bytes")  # noqa: TRY004 - ValueError is this module's validation contract
        # GCM IV is typically 12 bytes
        if len(self.iv) != 12:
            raise ValueError("IV must be 12 bytes for GCM")
        if len(self.tag) != 16:
            raise ValueError("Authentication tag must be 16 bytes")
