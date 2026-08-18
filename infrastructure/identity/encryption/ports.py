"""Ports for the identity encryption stack."""

from abc import ABC, abstractmethod


class IKeyProvider(ABC):
    """Port for Key Management Service (Vault)."""

    @abstractmethod
    def wrap_dek(self, dek: bytes) -> bytes:
        """Encrypt a Data Encryption Key using the KEK.

        Args:
            dek: Plaintext 256-bit DEK (32 bytes).

        Returns:
            Encrypted DEK as bytes.

        Raises:
            InfrastructureUnavailableError: If Vault is unreachable.
        """

    @abstractmethod
    def unwrap_dek(self, encrypted_dek: bytes) -> bytes:
        """Decrypt an encrypted DEK using the KEK.

        Args:
            encrypted_dek: Wrapped DEK from Vault.

        Returns:
            Plaintext DEK (32 bytes).

        Raises:
            InfrastructureUnavailableError: If Vault is unreachable.
            KeyProviderError: If decryption fails.
        """
