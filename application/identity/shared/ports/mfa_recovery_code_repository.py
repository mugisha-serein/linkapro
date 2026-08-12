"""MFA recovery-code repository port."""

import uuid
from typing import Protocol

from domain.identity.mfa import RecoveryCode


class MfaRecoveryCodeRepository(Protocol):
    def get_for_user(self, user_id: uuid.UUID) -> tuple[RecoveryCode, ...]: ...

    def save_for_user(
        self, user_id: uuid.UUID, recovery_codes: tuple[RecoveryCode, ...]
    ) -> None: ...

    def replace_for_user(
        self, user_id: uuid.UUID, recovery_codes: tuple[RecoveryCode, ...]
    ) -> None: ...


__all__ = ["MfaRecoveryCodeRepository"]
