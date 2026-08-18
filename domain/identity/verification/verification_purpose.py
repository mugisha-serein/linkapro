"""Verification challenge purposes."""

from enum import Enum


class VerificationPurpose(str, Enum):
    EMAIL = "email"
    # Re-verification of a newly submitted email address after a change
    # (the account is already verified; only the identifier changed).
    EMAIL_CHANGE = "email_change"
