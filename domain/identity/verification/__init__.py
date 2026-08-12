"""Identity verification domain model."""

from .email_verification_token import EmailVerificationToken
from .resend_policy import VerificationResendPolicy
from .verification_challenge import VerificationChallenge
from .verification_code import VerificationCode
from .verification_errors import (
    InvalidVerificationCode,
    VerificationAttemptLimitExceeded,
    VerificationAttemptsExhausted,
    VerificationChallengeConsumed,
    VerificationChallengeExpired,
    VerificationError,
    VerificationExpired,
    VerificationResendTooSoon,
)
from .verification_events import (
    UserVerified,
    VerificationAttemptFailed,
    VerificationChallengeIssued,
    VerificationChallengeResent,
    VerificationChallengeSucceeded,
)
from .verification_events import (
    VerificationChallengeExpired as VerificationChallengeExpiredEvent,
)
from .verification_policy import VerificationPolicy
from .verification_purpose import VerificationPurpose

__all__ = [
    "EmailVerificationToken",
    "InvalidVerificationCode",
    "UserVerified",
    "VerificationAttemptFailed",
    "VerificationAttemptLimitExceeded",
    "VerificationAttemptsExhausted",
    "VerificationChallenge",
    "VerificationChallengeConsumed",
    "VerificationChallengeExpired",
    "VerificationChallengeExpiredEvent",
    "VerificationChallengeIssued",
    "VerificationChallengeResent",
    "VerificationChallengeSucceeded",
    "VerificationCode",
    "VerificationError",
    "VerificationExpired",
    "VerificationPolicy",
    "VerificationPurpose",
    "VerificationResendPolicy",
    "VerificationResendTooSoon",
]
