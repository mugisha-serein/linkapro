"""Regenerate MFA recovery codes for an account."""

import uuid
from dataclasses import dataclass, field

from application.identity.errors import (
    MfaNotEnabledError,
    StepUpRequiredError,
    UserNotFoundError,
)
from application.identity.mfa.generate_recovery_codes import (
    GenerateRecoveryCodesCommand,
    GenerateRecoveryCodesUseCase,
)
from application.identity.shared.ports import AccountRepository, IdentityUnitOfWork


@dataclass(frozen=True)
class RegenerateRecoveryCodesCommand:
    user_id: uuid.UUID
    count: int = 10
    # Fail-closed: only callers that proved a fresh step-up grant may pass
    # True. The view sets it from the verified token claim; any other caller
    # must consciously supply it.
    step_up_verified: bool = field(default=False, repr=False)


class RegenerateRecoveryCodesUseCase:
    def __init__(
        self,
        *,
        account_repository: AccountRepository,
        generate_recovery_codes_use_case: GenerateRecoveryCodesUseCase,
        unit_of_work: IdentityUnitOfWork,
    ) -> None:
        self.account_repository = account_repository
        self.generate_recovery_codes_use_case = generate_recovery_codes_use_case
        self.unit_of_work = unit_of_work

    def execute(self, cmd: RegenerateRecoveryCodesCommand) -> tuple[str, ...]:
        if not cmd.step_up_verified:
            raise StepUpRequiredError(
                "Regenerating recovery codes requires step-up verification"
            )
        user = self.account_repository.get_by_id(cmd.user_id)
        if not user:
            raise UserNotFoundError("User not found")
        if not user.two_factor_enabled:
            raise MfaNotEnabledError(
                "Regenerating recovery codes requires two-factor authentication to be enabled"
            )

        # Single atomic replace: ``replace_for_user`` swaps the whole code set
        # in one write (Redis-backed in production), so there is never a window
        # where the account has zero codes — the old clear-then-generate pair
        # created exactly that window and could not be protected by a DB
        # transaction.
        #
        # The outer unit of work is intentional even though the only write
        # happens inside ``generate``'s own unit of work: it keeps this flow
        # shaped like the other credential flows (change_password / disable_mfa
        # / reset_password), and the nested Django atomic blocks degrade to
        # savepoints, so committing both is harmless.
        with self.unit_of_work as unit_of_work:
            plaintext_codes = self.generate_recovery_codes_use_case.execute(
                GenerateRecoveryCodesCommand(
                    user_id=cmd.user_id,
                    count=cmd.count,
                    step_up_verified=True,
                )
            )
            unit_of_work.commit()
        return plaintext_codes


__all__ = ["RegenerateRecoveryCodesCommand", "RegenerateRecoveryCodesUseCase"]
