"""Command for confirming MFA enrollment."""

import uuid
from dataclasses import dataclass, field

from domain.identity.verification import VerificationCode


@dataclass(frozen=True)
class VerifyTwoFactorSetupCommand:
    user_id: uuid.UUID
    token: VerificationCode = field(repr=False)
    # Fail-closed: True only when the caller proved a fresh step-up grant. When
    # MFA is already enabled, confirming a new secret REPLACES the enrolled
    # authenticator — a high-risk change that must not ride on a plain session.
    step_up_verified: bool = field(default=False, repr=False)


__all__ = ["VerifyTwoFactorSetupCommand"]
