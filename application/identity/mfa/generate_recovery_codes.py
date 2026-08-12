"""Generate MFA recovery codes for an account."""

import uuid
from dataclasses import dataclass, field

from application.identity.errors import (
    MfaNotEnabledError,
    StepUpRequiredError,
    UserNotFoundError,
)
from application.identity.shared.ports import (
    AccountRepository,
    IdentityUnitOfWork,
    IdGenerator,
    MfaRecoveryCodeRepository,
    RecoveryCodeGenerator,
    RecoveryCodeHasher,
)
from domain.identity.mfa import RecoveryCode


@dataclass(frozen=True)
class GenerateRecoveryCodesCommand:
    user_id: uuid.UUID
    count: int = 10
    # Fail-closed: only callers that proved a fresh step-up grant may pass
    # True. The view sets it from the verified token claim; any other caller
    # must consciously supply it.
    step_up_verified: bool = field(default=False, repr=False)


class GenerateRecoveryCodesUseCase:
    def __init__(
        self,
        *,
        account_repository: AccountRepository,
        recovery_code_repository: MfaRecoveryCodeRepository,
        recovery_code_generator: RecoveryCodeGenerator,
        recovery_code_hasher: RecoveryCodeHasher,
        id_generator: IdGenerator,
        unit_of_work: IdentityUnitOfWork,
    ) -> None:
        self.account_repository = account_repository
        self.recovery_code_repository = recovery_code_repository
        self.recovery_code_generator = recovery_code_generator
        self.recovery_code_hasher = recovery_code_hasher
        self.id_generator = id_generator
        self.unit_of_work = unit_of_work

    def execute(self, cmd: GenerateRecoveryCodesCommand) -> tuple[str, ...]:
        if not cmd.step_up_verified:
            raise StepUpRequiredError(
                "Generating recovery codes requires step-up verification"
            )
        if cmd.count <= 0:
            raise ValueError("Recovery code count must be positive")
        user = self.account_repository.get_by_id(cmd.user_id)
        if not user:
            raise UserNotFoundError("User not found")
        if not user.two_factor_enabled:
            raise MfaNotEnabledError(
                "Generating recovery codes requires two-factor authentication to be enabled"
            )

        plaintext_codes = tuple(
            self.recovery_code_generator.generate() for _ in range(cmd.count)
        )
        recovery_codes = tuple(
            RecoveryCode(
                id=self.id_generator.new_id(),
                code_hash=self.recovery_code_hasher.hash_recovery_code(code),
            )
            for code in plaintext_codes
        )
        with self.unit_of_work as unit_of_work:
            self.recovery_code_repository.replace_for_user(user.id, recovery_codes)
            unit_of_work.commit()
        return plaintext_codes


__all__ = ["GenerateRecoveryCodesCommand", "GenerateRecoveryCodesUseCase"]
