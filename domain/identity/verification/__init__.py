"""Identity verification domain model."""
from .resend_policy import VerificationResendPolicy
from .email_verification_token import EmailVerificationToken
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
    VerificationChallengeExpired as VerificationChallengeExpiredEvent,
    VerificationChallengeIssued,
    VerificationChallengeResent,
    VerificationChallengeSucceeded,
)
from .verification_policy import VerificationPolicy
from .verification_purpose import VerificationPurpose

__all__ = [
    "InvalidVerificationCode",
    "EmailVerificationToken",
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
