"""TOTP secret persistence port."""

import uuid
from abc import ABC, abstractmethod

from domain.identity.mfa import TOTPSecret


class TotpSecretRepository(ABC):
    @abstractmethod
    def set_totp_secret(self, user_id: uuid.UUID, secret: TOTPSecret) -> None:
        """Persist the user's TOTP secret."""

    @abstractmethod
    def get_totp_secret(self, user_id: uuid.UUID) -> TOTPSecret | None:
        """Retrieve the user's TOTP secret."""

    @abstractmethod
    def clear_totp_secret(self, user_id: uuid.UUID) -> None:
        """Clear the user's TOTP secret."""


__all__ = ["TotpSecretRepository"]
