from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from application.identity.errors import (
    DuplicateUserError,
    InvalidCredentialsError,
    MfaNotEnabledError,
    StepUpRequiredError,
    UserNotFoundError,
)
from application.identity.mfa.disable_mfa_command import DisableMfaCommand
from domain.identity.credentials import PasswordReuseNotAllowed, PlainPassword
from domain.identity.sessions import MalformedRefreshToken
from infrastructure.identity.jwt_token_service import STEP_UP_TOKEN_LIFETIME_SECONDS
from interface.common.api_responses import api_error, api_success
from interface.identity.services import (
    get_change_email_use_case,
    get_change_password_use_case,
    get_disable_mfa_use_case,
    get_generate_recovery_codes_use_case,
    get_regenerate_recovery_codes_use_case,
    get_step_up_access_use_case,
)
from interface.identity.shared.cookies import clear_auth_cookies
from interface.identity.shared.serializers import (
    ChangeEmailSerializer,
    ChangePasswordSerializer,
    RecoveryCodesSerializer,
    StepUpAccessSerializer,
)
from interface.identity.throttles import (
    EmailVerificationEmailThrottle,
    EmailVerificationIPThrottle,
    EmailVerificationRateLimited,
)
from interface.identity.token_throttles import (
    PasswordChangeIPThrottle,
    PasswordChangeRateLimited,
    PasswordChangeUserThrottle,
    StepUpAccessIPThrottle,
    StepUpAccessRateLimited,
    StepUpAccessUserThrottle,
)


def _bearer_token(request) -> str | None:
    header = request.headers.get("Authorization", "")
    if header.lower().startswith("bearer "):
        return header[7:].strip()
    return None


def _step_up_required_response(request):
    return api_error(
        code="step_up_required",
        message="Re-authentication is required to continue.",
        status=status.HTTP_403_FORBIDDEN,
        request=request,
    )


def _has_step_up(request) -> bool:
    """True when the access token carries a fresh ``step_up`` claim."""
    token = getattr(request, "auth", None)
    return bool(token is not None and hasattr(token, "get") and token.get("step_up"))


def _require_step_up(request):
    """Return a 403 Response when the access token lacks a fresh step-up grant."""
    if not _has_step_up(request):
        return _step_up_required_response(request)
    return None


class StepUpAccessView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [StepUpAccessIPThrottle, StepUpAccessUserThrottle]

    def throttled(self, request, wait):
        raise StepUpAccessRateLimited(wait=wait, request=request)

    def post(self, request):
        serializer = StepUpAccessSerializer(data=request.data)
        if not serializer.is_valid():
            return api_error(
                code="step_up_validation_failed",
                message="Please fix the highlighted fields.",
                field_errors=serializer.errors,
                status=status.HTTP_400_BAD_REQUEST,
                request=request,
            )
        try:
            step_up_token = get_step_up_access_use_case().execute(
                user_id=request.user.id,
                plain_password=PlainPassword(serializer.validated_data["password"]),
                original_token=_bearer_token(request),
            )
        except (InvalidCredentialsError, UserNotFoundError):
            return api_error(
                code="invalid_credentials",
                message="Invalid password.",
                field_errors={"password": ["Invalid password."]},
                status=status.HTTP_400_BAD_REQUEST,
                request=request,
            )
        except MalformedRefreshToken:
            return api_error(
                code="authentication_required",
                message="Authentication required.",
                status=status.HTTP_401_UNAUTHORIZED,
                request=request,
            )
        return api_success(
            code="step_up_granted",
            message="Re-authentication successful.",
            data={
                "access": step_up_token,
                "token_type": "Bearer",
                "expires_in": STEP_UP_TOKEN_LIFETIME_SECONDS,
            },
            request=request,
        )


class ChangePasswordView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [PasswordChangeIPThrottle, PasswordChangeUserThrottle]

    def throttled(self, request, wait):
        raise PasswordChangeRateLimited(wait=wait, request=request)

    def post(self, request):
        serializer = ChangePasswordSerializer(data=request.data)
        if not serializer.is_valid():
            return api_error(
                code="password_change_validation_failed",
                message="Please fix the highlighted fields.",
                field_errors=serializer.errors,
                status=status.HTTP_400_BAD_REQUEST,
                request=request,
            )
        try:
            get_change_password_use_case().execute(
                serializer.to_command(user_id=request.user.id)
            )
        except InvalidCredentialsError:
            return api_error(
                code="invalid_credentials",
                message="Invalid current password.",
                field_errors={"current_password": ["Invalid current password."]},
                status=status.HTTP_400_BAD_REQUEST,
                request=request,
            )
        except PasswordReuseNotAllowed:
            return api_error(
                code="password_change_validation_failed",
                message="Please fix the highlighted fields.",
                field_errors={
                    "new_password": ["Choose a password you have not used recently."]
                },
                status=status.HTTP_400_BAD_REQUEST,
                request=request,
            )
        response = api_success(
            code="password_changed",
            message="Password changed successfully.",
            data={},
            request=request,
        )
        clear_auth_cookies(response)
        return response


class ChangeEmailView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [EmailVerificationIPThrottle, EmailVerificationEmailThrottle]

    def throttled(self, request, wait):
        raise EmailVerificationRateLimited(wait=wait, request=request)

    def post(self, request):
        serializer = ChangeEmailSerializer(data=request.data)
        if not serializer.is_valid():
            return api_error(
                code="email_change_validation_failed",
                message="Please fix the highlighted fields.",
                field_errors=serializer.errors,
                status=status.HTTP_400_BAD_REQUEST,
                request=request,
            )
        try:
            result = get_change_email_use_case().execute(
                serializer.to_command(user_id=request.user.id)
            )
        except InvalidCredentialsError:
            return api_error(
                code="invalid_credentials",
                message="Invalid password.",
                field_errors={"password": ["Invalid password."]},
                status=status.HTTP_400_BAD_REQUEST,
                request=request,
            )
        except DuplicateUserError:
            return api_error(
                code="email_change_validation_failed",
                message="Please fix the highlighted fields.",
                field_errors={"email": ["Unable to use this email address."]},
                status=status.HTTP_400_BAD_REQUEST,
                request=request,
            )
        except UserNotFoundError:
            return api_error(
                code="email_change_failed",
                message="Unable to change your email address.",
                status=status.HTTP_400_BAD_REQUEST,
                request=request,
            )
        response = api_success(
            code="email_change_requested",
            message="Email change initiated. Verify the new address to sign in.",
            data={"challenge_id": result.challenge_id},
            request=request,
        )
        clear_auth_cookies(response)
        return response


class DisableMfaView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        step_up_response = _require_step_up(request)
        if step_up_response is not None:
            return step_up_response
        try:
            get_disable_mfa_use_case().execute(
                DisableMfaCommand(
                    user_id=request.user.id,
                    step_up_verified=_has_step_up(request),
                )
            )
        except StepUpRequiredError:
            return _step_up_required_response(request)
        except UserNotFoundError:
            return api_error(
                code="mfa_disable_failed",
                message="Unable to disable two-factor authentication.",
                status=status.HTTP_400_BAD_REQUEST,
                request=request,
            )
        return api_success(
            code="mfa_disabled",
            message="Two-factor authentication disabled.",
            data={},
            request=request,
        )


class GenerateRecoveryCodesView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        step_up_response = _require_step_up(request)
        if step_up_response is not None:
            return step_up_response
        serializer = RecoveryCodesSerializer(data=request.data)
        if not serializer.is_valid():
            return api_error(
                code="recovery_codes_validation_failed",
                message="Please fix the highlighted fields.",
                field_errors=serializer.errors,
                status=status.HTTP_400_BAD_REQUEST,
                request=request,
            )
        try:
            codes = get_generate_recovery_codes_use_case().execute(
                serializer.to_generate_command(
                    user_id=request.user.id,
                    step_up_verified=_has_step_up(request),
                )
            )
        except StepUpRequiredError:
            return _step_up_required_response(request)
        except MfaNotEnabledError:
            return api_error(
                code="mfa_not_enabled",
                message="Two-factor authentication must be enabled to generate recovery codes.",
                status=status.HTTP_400_BAD_REQUEST,
                request=request,
            )
        return api_success(
            code="recovery_codes_generated",
            message="Recovery codes generated.",
            data={"codes": list(codes)},
            request=request,
        )


class RegenerateRecoveryCodesView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        step_up_response = _require_step_up(request)
        if step_up_response is not None:
            return step_up_response
        serializer = RecoveryCodesSerializer(data=request.data)
        if not serializer.is_valid():
            return api_error(
                code="recovery_codes_validation_failed",
                message="Please fix the highlighted fields.",
                field_errors=serializer.errors,
                status=status.HTTP_400_BAD_REQUEST,
                request=request,
            )
        try:
            codes = get_regenerate_recovery_codes_use_case().execute(
                serializer.to_regenerate_command(
                    user_id=request.user.id,
                    step_up_verified=_has_step_up(request),
                )
            )
        except StepUpRequiredError:
            return _step_up_required_response(request)
        except MfaNotEnabledError:
            return api_error(
                code="mfa_not_enabled",
                message="Two-factor authentication must be enabled to regenerate recovery codes.",
                status=status.HTTP_400_BAD_REQUEST,
                request=request,
            )
        return api_success(
            code="recovery_codes_regenerated",
            message="Recovery codes regenerated.",
            data={"codes": list(codes)},
            request=request,
        )
