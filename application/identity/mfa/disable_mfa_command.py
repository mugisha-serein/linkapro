"""Command for disabling MFA."""

from dataclasses import dataclass, field
import uuid


@dataclass(frozen=True)
class DisableMfaCommand:
    user_id: uuid.UUID
    # Fail-closed: only callers that proved a fresh step-up grant may pass
    # True. The view sets it from the verified token claim; any other caller
    # must consciously supply it.
    step_up_verified: bool = field(default=False, repr=False)


__all__ = ["DisableMfaCommand"]
