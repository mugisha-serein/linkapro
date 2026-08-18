from __future__ import annotations

import base64
import logging
from io import BytesIO

import qrcode
from django.shortcuts import redirect
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.views import APIView

from application.identity.authentication import AuthenticationStatus
from application.identity.errors import (
    EmailVerificationRequiredError,
    InvalidCredentialsError,
    InvalidTwoFactorCodeError,
    OAuthAccountLinkRequiresConfirmation,
    OAuthLinkGrantInvalidError,
    OAuthRelinkRequiresStepUp,
    StepUpRequiredError,
    UserNotFoundError,
)
from application.identity.mfa.begin_mfa_enrollment_command import EnableTwoFactorCommand
from application.identity.mfa.confirm_mfa_enrollment_command import (
    VerifyTwoFactorSetupCommand,
)
from application.identity.oauth.pending_oauth_link import issue_pending_oauth_link
from domain.identity.account import AccountRole
from domain.shared.utils import utc_now
from interface.common.api_responses import api_error, api_success
from interface.identity.services import (
    get_command_handlers,
    get_confirm_oauth_link_use_case,
    get_google_login_use_case,
    get_google_oauth_adapter,
    get_pending_oauth_link_store,
)
from interface.identity.shared.cookies import (
    clear_auth_cookies,
    clear_mfa_temp_cookie,
    clear_pending_oauth_link_cookie,
    extract_mfa_temp_token,
    extract_pending_oauth_link_grant,
    get_mfa_temp_cookie_max_age,
    set_mfa_temp_cookie,
    set_pending_oauth_link_cookie,
    set_refresh_cookie,
)
from interface.identity.shared.oauth_state_wiring import (
    OAUTH_STATE_COOKIE_NAME,
    clear_oauth_state_cookie,
    consume_oauth_state,
    issue_oauth_state,
    set_oauth_state_cookie,
)
from interface.identity.shared.serializers import (
    ConfirmOAuthLinkSerializer,
    TwoFactorLoginSerializer,
    TwoFactorSetupVerifySerializer,
)
from interface.identity.throttles import (
    AuthRateLimited,
    GoogleOAuthIPThrottle,
    TwoFactorEnrollmentThrottle,
    TwoFactorIPThrottle,
    TwoFactorRateLimited,
    TwoFactorTempTokenThrottle,
    clear_mfa_failures,
    is_mfa_locked_out,
    record_mfa_failure,
)

from .auth import (
    _auth_error_response,
    _bootstrap_user_payload,
    _frontend_url,
    _log_mfa_required_without_temp_token,
    _no_store_redirect,
    _rate_limited_response,
    _redirect_error,
)
from .security import _has_step_up

logger = logging.getLogger(__name__)

CONFIRM_GOOGLE_LINK_FRONTEND_PATH = "/auth/confirm-google-link"


def _qr_code_base64(value: str) -> str:
    img = qrcode.make(value)
    buffer = BytesIO()
    img.save(buffer, format="PNG")
    return base64.b64encode(buffer.getvalue()).decode()


def _start_pending_link_confirmation(command, *, role: str):
    """Persist a deferred Google auto-link and hand the browser a grant cookie.

    The Google authorization code was already exchanged for single-use tokens;
    throwing them away would force the user to redo the whole OAuth dance. The
    tokens are stored encrypted behind a random grant that is only usable with
    the account password (see ConfirmOAuthLinkView).
    """
    logger.info(
        "google_oauth_link_confirmation_required",
        extra={"signup_role": role},
    )
    link = issue_pending_oauth_link(command=command, now=utc_now())
    try:
        get_pending_oauth_link_store().save(link)
    except Exception as exc:
        logger.warning(
            "google_oauth_pending_link_persist_failed",
            extra={"error_type": exc.__class__.__name__},
            exc_info=True,
        )
        response = _redirect_error("oauth_step_up_required")
        clear_oauth_state_cookie(response)
        clear_auth_cookies(response)
        clear_mfa_temp_cookie(response)
        return response
    response = _no_store_redirect(
        f"{_frontend_url()}{CONFIRM_GOOGLE_LINK_FRONTEND_PATH}"
    )
    clear_oauth_state_cookie(response)
    clear_auth_cookies(response)
    clear_mfa_temp_cookie(response)
    set_pending_oauth_link_cookie(response, link.grant)
    return response


class EnableTwoFactorView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [TwoFactorEnrollmentThrottle]

    def throttled(self, request, wait):
        raise TwoFactorRateLimited(wait=wait, request=request)

    def post(self, request):
        cmd = EnableTwoFactorCommand(user_id=request.user.id)
        handlers = get_command_handlers()
        try:
            setup_dto = handlers.enable_two_factor(cmd)
            return api_success(
                code="mfa_setup_started",
                message="Two-factor setup started.",
                data={
                    "enrollment_id": setup_dto.enrollment_id,
                    "secret": setup_dto.secret,
                    "provisioning_uri": setup_dto.provisioning_uri,
                    "qr_code_base64": _qr_code_base64(setup_dto.provisioning_uri),
                },
                request=request,
            )
        except UserNotFoundError:
            return api_error(
                code="mfa_setup_failed",
                message="Unable to start two-factor setup.",
                status=status.HTTP_400_BAD_REQUEST,
                request=request,
            )


class VerifyTwoFactorSetupView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [TwoFactorEnrollmentThrottle]

    def throttled(self, request, wait):
        raise TwoFactorRateLimited(wait=wait, request=request)

    def post(self, request):
        serializer = TwoFactorSetupVerifySerializer(data=request.data)
        if not serializer.is_valid():
            return api_error(
                code="mfa_setup_validation_failed",
                message="Please fix the highlighted fields.",
                field_errors=serializer.errors,
                status=status.HTTP_400_BAD_REQUEST,
                request=request,
            )
        cmd = VerifyTwoFactorSetupCommand(
            user_id=request.user.id,
            token=serializer.verification_code(),
            step_up_verified=_has_step_up(request),
        )
        handlers = get_command_handlers()
        try:
            handlers.verify_two_factor_setup(cmd)
            return api_success(
                code="mfa_enabled",
                message="Two-factor authentication enabled.",
                data={},
                request=request,
            )
        except StepUpRequiredError:
            return api_error(
                code="step_up_required",
                message="Re-authentication is required to replace your authenticator.",
                status=status.HTTP_403_FORBIDDEN,
                request=request,
            )
        except InvalidTwoFactorCodeError:
            return api_error(
                code="mfa_setup_verification_failed",
                message="Invalid verification code.",
                field_errors={"token": ["Invalid verification code."]},
                status=status.HTTP_400_BAD_REQUEST,
                request=request,
            )


class LoginTwoFactorView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [TwoFactorIPThrottle, TwoFactorTempTokenThrottle]

    def throttled(self, request, wait):
        raise TwoFactorRateLimited(wait=wait, request=request)

    def post(self, request):
        data = request.data.copy()
        if not data.get("temp_token"):
            temp_token_from_cookie = extract_mfa_temp_token(request)
            if temp_token_from_cookie:
                data["temp_token"] = temp_token_from_cookie

        serializer = TwoFactorLoginSerializer(data=data)
        if not serializer.is_valid():
            return api_error(
                code="mfa_validation_failed",
                message="Please fix the highlighted fields.",
                field_errors=serializer.errors,
                status=status.HTTP_400_BAD_REQUEST,
                request=request,
            )

        temp_token = serializer.validated_data["temp_token"]
        if is_mfa_locked_out(request, temp_token):
            return _rate_limited_response(
                code="mfa_rate_limited",
                message="Too many verification attempts. Please try again later.",
                request=request,
            )

        cmd = serializer.to_command()
        auth_result = get_command_handlers().login_two_factor(cmd)
        if auth_result.status is not AuthenticationStatus.AUTHENTICATED:
            record_mfa_failure(request, temp_token, auth_status=auth_result.status)
            response = _auth_error_response(auth_result.status, request=request)
            clear_auth_cookies(response)
            return response

        user = auth_result.user
        clear_mfa_failures(request, temp_token, user_id=getattr(user, "id", None))
        response = api_success(
            code="mfa_login_completed",
            message="Signed in successfully.",
            data={
                "access": auth_result.access_token,
                "token_type": "Bearer",
                "user": auth_result.bootstrap_user or _bootstrap_user_payload(user),
            },
            status=status.HTTP_200_OK,
            request=request,
        )
        clear_mfa_temp_cookie(response)
        set_refresh_cookie(response, auth_result.refresh_token)
        return response


def _result_refresh_token(result) -> str | None:
    return getattr(result, "refresh_token", None) or getattr(result, "refresh", None)


class GoogleLoginView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [GoogleOAuthIPThrottle]

    def throttled(self, request, wait):
        raise AuthRateLimited(wait=wait, request=request)

    def get(self, request):
        from interface.identity.shared.oauth_state_wiring import (
            ALLOWED_OAUTH_SIGNUP_ROLES,
        )

        signup_role = (request.GET.get("role") or "").strip().lower()
        if signup_role not in ALLOWED_OAUTH_SIGNUP_ROLES:
            return _redirect_error("invalid_role")

        adapter = get_google_oauth_adapter()
        try:
            challenge = issue_oauth_state(signup_role)
            # The state's nonce doubles as the OpenID ``nonce``: Google echoes
            # it back inside the id_token, where the adapter verifies it, so a
            # captured id_token cannot be replayed into a different session.
            auth_url = adapter.build_auth_url(
                state=challenge.state, nonce=challenge.nonce
            )
        except Exception:  # noqa: BLE001 - deliberate boundary catch
            return _redirect_error("oauth_not_configured")
        response = redirect(auth_url)
        set_oauth_state_cookie(response, challenge)
        return response


class GoogleCallbackView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [GoogleOAuthIPThrottle]

    def throttled(self, request, wait):
        raise AuthRateLimited(wait=wait, request=request)

    def get(self, request):
        oauth_error = request.GET.get("error")
        if oauth_error:
            response = _redirect_error(oauth_error)
            clear_oauth_state_cookie(response)
            clear_auth_cookies(response)
            clear_mfa_temp_cookie(response)
            return response

        code = request.GET.get("code")
        if not code:
            response = _redirect_error("missing_code")
            clear_oauth_state_cookie(response)
            clear_auth_cookies(response)
            clear_mfa_temp_cookie(response)
            return response
        frontend_url = _frontend_url()

        state_result = consume_oauth_state(
            request.GET.get("state"),
            request.COOKIES.get(OAUTH_STATE_COOKIE_NAME),
        )
        if not state_result:
            response = _redirect_error("oauth_failed")
            clear_oauth_state_cookie(response)
            clear_auth_cookies(response)
            clear_mfa_temp_cookie(response)
            return response

        adapter = get_google_oauth_adapter()
        try:
            signup_role = AccountRole(state_result.role)
            command = adapter.build_login_command(
                code,
                signup_role=signup_role,
                nonce=state_result.nonce,
            )
            result = get_google_login_use_case().execute(command)
        except OAuthAccountLinkRequiresConfirmation:
            return _start_pending_link_confirmation(command, role=state_result.role)
        except OAuthRelinkRequiresStepUp:
            logger.info(
                "google_oauth_step_up_required",
                extra={"signup_role": state_result.role},
            )
            response = _redirect_error("oauth_step_up_required")
            clear_oauth_state_cookie(response)
            clear_auth_cookies(response)
            clear_mfa_temp_cookie(response)
            return response
        except EmailVerificationRequiredError:
            # An unverified account cannot complete sign-in; hand the browser
            # back to the frontend so it can route to the verify/resend screen
            # instead of showing a generic OAuth failure.
            logger.info(
                "google_oauth_email_verification_required",
                extra={"signup_role": state_result.role},
            )
            response = _redirect_error("email_verification_required")
            clear_oauth_state_cookie(response)
            clear_auth_cookies(response)
            clear_mfa_temp_cookie(response)
            return response
        except Exception as exc:
            logger.warning(
                "google_oauth_callback_failed",
                extra={"error_type": exc.__class__.__name__},
                exc_info=True,
            )
            response = _redirect_error("oauth_failed")
            clear_oauth_state_cookie(response)
            clear_auth_cookies(response)
            clear_mfa_temp_cookie(response)
            return response

        if result.requires_2fa:
            if not result.temp_token:
                _log_mfa_required_without_temp_token(
                    request, signup_role=state_result.role
                )
                response = _redirect_error("oauth_failed")
                clear_oauth_state_cookie(response)
                clear_auth_cookies(response)
                clear_mfa_temp_cookie(response)
                return response
            response = _no_store_redirect(f"{frontend_url}/auth/2fa")
            clear_oauth_state_cookie(response)
            clear_auth_cookies(response)
            set_mfa_temp_cookie(response, result.temp_token)
            return response

        response = _no_store_redirect(f"{frontend_url}/auth/success")
        clear_oauth_state_cookie(response)
        clear_mfa_temp_cookie(response)
        refresh_token = _result_refresh_token(result)
        if refresh_token:
            set_refresh_cookie(response, refresh_token)
        return response


class ConfirmOAuthLinkView(APIView):
    """Complete a deferred Google auto-link with the account owner's password."""

    permission_classes = [AllowAny]
    throttle_classes = [GoogleOAuthIPThrottle]

    def throttled(self, request, wait):
        raise AuthRateLimited(wait=wait, request=request)

    def post(self, request):
        data = request.data.copy()
        if not data.get("grant"):
            grant_from_cookie = extract_pending_oauth_link_grant(request)
            if grant_from_cookie:
                data["grant"] = grant_from_cookie

        serializer = ConfirmOAuthLinkSerializer(data=data)
        if not serializer.is_valid():
            return api_error(
                code="oauth_link_validation_failed",
                message="Please fix the highlighted fields.",
                field_errors=serializer.errors,
                status=status.HTTP_400_BAD_REQUEST,
                request=request,
            )

        try:
            result = get_confirm_oauth_link_use_case().execute(serializer.to_command())
        except OAuthLinkGrantInvalidError:
            response = api_error(
                code="oauth_link_expired",
                message="This Google sign-in link has expired. Please sign in with Google again.",
                status=status.HTTP_401_UNAUTHORIZED,
                request=request,
            )
            clear_pending_oauth_link_cookie(response)
            return response
        except InvalidCredentialsError:
            return api_error(
                code="invalid_credentials",
                message="Invalid email or password.",
                status=status.HTTP_401_UNAUTHORIZED,
                request=request,
            )
        except OAuthRelinkRequiresStepUp:
            # The linking decision changed between the callback and this
            # confirmation (e.g. the Google identity was claimed elsewhere);
            # fail closed rather than relinking cross-account.
            response = api_error(
                code="oauth_link_failed",
                message="Unable to link this Google account. Please try again.",
                status=status.HTTP_400_BAD_REQUEST,
                request=request,
            )
            clear_pending_oauth_link_cookie(response)
            return response
        except EmailVerificationRequiredError:
            # The account owner proved the password but the account has not
            # verified its email yet — the re-run Google login defers to the
            # verification flow. Surface a clean JSON response instead of a
            # 500, and clear the spent grant cookie; the user verifies their
            # email, then redoes Google sign-in.
            logger.info("google_oauth_confirm_link_email_verification_required")
            response = api_error(
                code="email_verification_required",
                message="Please verify your email address to sign in.",
                status=status.HTTP_401_UNAUTHORIZED,
                request=request,
            )
            clear_pending_oauth_link_cookie(response)
            clear_auth_cookies(response)
            return response

        if result.requires_2fa:
            if not result.temp_token:
                _log_mfa_required_without_temp_token(request)
                response = api_error(
                    code="mfa_challenge_failed",
                    message="Unable to start two-factor authentication. Please try again.",
                    status=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    request=request,
                )
                clear_pending_oauth_link_cookie(response)
                clear_auth_cookies(response)
                return response
            response = api_success(
                code="mfa_required",
                message="Two-factor authentication is required.",
                data={
                    "requires_2fa": True,
                    "expires_in": get_mfa_temp_cookie_max_age(),
                },
                request=request,
            )
            clear_pending_oauth_link_cookie(response)
            clear_auth_cookies(response)
            set_mfa_temp_cookie(response, result.temp_token)
            return response

        response = api_success(
            code="google_link_confirmed",
            message="Signed in successfully.",
            data={
                "access": result.access,
                "token_type": "Bearer",
                "user": result.bootstrap_user or {},
            },
            request=request,
        )
        clear_pending_oauth_link_cookie(response)
        refresh_token = _result_refresh_token(result)
        if refresh_token:
            set_refresh_cookie(response, refresh_token)
        return response
