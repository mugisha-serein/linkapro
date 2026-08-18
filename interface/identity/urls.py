from django.urls import re_path

from .token_throttles import (
    TokenRefreshFingerprintThrottle,
    TokenRefreshIPThrottle,
    TokenRefreshRateLimited,
    TokenRevokeFingerprintThrottle,
    TokenRevokeIPThrottle,
    TokenRevokeRateLimited,
)
from .views.account_admin import (
    AssignRoleView,
    ReactivateAccountView,
    RestoreAccountView,
    SuspendAccountView,
    UnlockAccountView,
)
from .views.auth import LoginView, ProfileView, RegisterView
from .views.mfa import (
    ConfirmOAuthLinkView,
    EnableTwoFactorView,
    GoogleCallbackView,
    GoogleLoginView,
    LoginTwoFactorView,
    VerifyTwoFactorSetupView,
)
from .views.password import (
    ForgotPasswordView,
    ResetPasswordView,
    SessionRevokingSetupPasswordView,
)
from .views.security import (
    ChangeEmailView,
    ChangePasswordView,
    DisableMfaView,
    GenerateRecoveryCodesView,
    RegenerateRecoveryCodesView,
    StepUpAccessView,
)
from .views.session import (
    ActiveSessionsView,
    RevokeNamedSessionView,
    RevokeOtherSessionsView,
    TokenRefreshView,
    TokenRevokeView,
)
from .views.verification import (
    RequestEmailVerificationView,
    ResendEmailVerificationView,
    VerifyEmailView,
)

# Every identity endpoint is registered with an OPTIONAL trailing slash
# (``/?$``), so each has exactly one canonical pattern and responds identically
# with or without the slash. This removes the duplicate no-slash aliases and
# the ``token/refresh``/``token/revoke`` variants, and — critically — prevents
# Django's APPEND_SLASH redirect from raising a RuntimeError/500 for POST
# bodies sent to a URL without a trailing slash.
_UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"


class ThrottledTokenRefreshView(TokenRefreshView):
    throttle_classes = [TokenRefreshIPThrottle, TokenRefreshFingerprintThrottle]

    def throttled(self, request, wait):
        raise TokenRefreshRateLimited(wait=wait, request=request)


class ThrottledTokenRevokeView(TokenRevokeView):
    throttle_classes = [TokenRevokeIPThrottle, TokenRevokeFingerprintThrottle]

    def throttled(self, request, wait):
        raise TokenRevokeRateLimited(wait=wait, request=request)


urlpatterns = [
    re_path(r"^register/?$", RegisterView.as_view(), name="register"),
    re_path(r"^login/?$", LoginView.as_view(), name="login"),
    re_path(r"^profile/?$", ProfileView.as_view(), name="profile"),
    re_path(r"^users/me/?$", ProfileView.as_view(), name="users-me"),
    re_path(
        rf"^users/(?P<user_id>{_UUID})/assign-role/?$",
        AssignRoleView.as_view(),
        name="assign-role",
    ),
    re_path(
        rf"^users/(?P<user_id>{_UUID})/suspend/?$",
        SuspendAccountView.as_view(),
        name="suspend-account",
    ),
    re_path(
        rf"^users/(?P<user_id>{_UUID})/restore/?$",
        RestoreAccountView.as_view(),
        name="restore-account",
    ),
    re_path(
        rf"^users/(?P<user_id>{_UUID})/reactivate/?$",
        ReactivateAccountView.as_view(),
        name="reactivate-account",
    ),
    re_path(
        rf"^users/(?P<user_id>{_UUID})/unlock/?$",
        UnlockAccountView.as_view(),
        name="unlock-account",
    ),
    re_path(
        r"^change-password/?$", ChangePasswordView.as_view(), name="change-password"
    ),
    re_path(r"^change-email/?$", ChangeEmailView.as_view(), name="change-email"),
    re_path(r"^auth/step-up/?$", StepUpAccessView.as_view(), name="step-up"),
    re_path(
        r"^setup-password/?$",
        SessionRevokingSetupPasswordView.as_view(),
        name="setup-password",
    ),
    re_path(
        r"^forgot-password/?$", ForgotPasswordView.as_view(), name="forgot-password"
    ),
    re_path(r"^reset-password/?$", ResetPasswordView.as_view(), name="reset-password"),
    re_path(
        r"^email-verification/request/?$",
        RequestEmailVerificationView.as_view(),
        name="request-email-verification",
    ),
    re_path(
        rf"^email-verification/(?P<challenge_id>{_UUID})/resend/?$",
        ResendEmailVerificationView.as_view(),
        name="resend-email-verification",
    ),
    re_path(
        r"^email-verification/verify/?$", VerifyEmailView.as_view(), name="verify-email"
    ),
    re_path(r"^refresh/?$", ThrottledTokenRefreshView.as_view(), name="refresh"),
    re_path(r"^revoke/?$", ThrottledTokenRevokeView.as_view(), name="revoke"),
    re_path(r"^sessions/?$", ActiveSessionsView.as_view(), name="active-sessions"),
    re_path(
        rf"^sessions/(?P<session_id>{_UUID})/revoke/?$",
        RevokeNamedSessionView.as_view(),
        name="revoke-named-session",
    ),
    re_path(
        r"^sessions/revoke-other/?$",
        RevokeOtherSessionsView.as_view(),
        name="revoke-other-sessions",
    ),
    re_path(r"^2fa/enable/?$", EnableTwoFactorView.as_view(), name="2fa-enable"),
    re_path(
        r"^2fa/verify-setup/?$",
        VerifyTwoFactorSetupView.as_view(),
        name="2fa-verify-setup",
    ),
    re_path(r"^2fa/login/?$", LoginTwoFactorView.as_view(), name="2fa-login"),
    re_path(r"^2fa/disable/?$", DisableMfaView.as_view(), name="2fa-disable"),
    re_path(
        r"^2fa/recovery-codes/?$",
        GenerateRecoveryCodesView.as_view(),
        name="2fa-recovery-codes",
    ),
    re_path(
        r"^2fa/recovery-codes/regenerate/?$",
        RegenerateRecoveryCodesView.as_view(),
        name="2fa-recovery-codes-regenerate",
    ),
    re_path(r"^auth/google/?$", GoogleLoginView.as_view(), name="google-login"),
    re_path(
        r"^auth/google/callback/?$",
        GoogleCallbackView.as_view(),
        name="google-callback",
    ),
    re_path(
        r"^auth/google/confirm-link/?$",
        ConfirmOAuthLinkView.as_view(),
        name="google-confirm-link",
    ),
]
