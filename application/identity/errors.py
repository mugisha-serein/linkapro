class UserNotFoundError(ValueError):
    pass


class DuplicateUserError(ValueError):
    pass


class InvalidCredentialsError(ValueError):
    pass


class InvalidTwoFactorCodeError(ValueError):
    pass


class OAuthRelinkRequiresStepUp(ValueError):
    pass


class OAuthAccountLinkRequiresConfirmation(OAuthRelinkRequiresStepUp):
    """Linking a brand-new Google identity to a password account needs the
    account owner's password confirmation before it may proceed."""

    pass


class OAuthLinkGrantInvalidError(ValueError):
    """A pending OAuth link grant is missing, expired, or already consumed."""

    pass


class OAuthUnlinkWouldRemoveOnlyAuthenticationMethod(ValueError):
    pass


class StepUpRequiredError(ValueError):
    """Raised when a sensitive account action lacks a fresh step-up grant."""

    pass


class EmailVerificationRequiredError(ValueError):
    """Raised when a login attempt (e.g. OAuth) hits an account that must
    verify its email address before it may authenticate."""

    pass


class MfaNotEnabledError(ValueError):
    """Raised when a flow requires two-factor authentication to be enabled."""

    pass
