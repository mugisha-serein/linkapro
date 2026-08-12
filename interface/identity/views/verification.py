import uuid

from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.views import APIView

from application.identity.errors import InvalidCredentialsError, UserNotFoundError
from application.identity.verification import VerifyEmailCommand
from domain.identity.credentials import Email, InvalidEmailError
from domain.identity.verification import (
    EmailVerificationToken,
    VerificationResendTooSoon,
)
from interface.common.api_responses import api_error, api_success
from interface.identity.services import (
    get_command_handlers,
    get_request_email_verification_by_email_use_case,
    get_request_email_verification_use_case,
    get_resend_email_verification_use_case,
)
from interface.identity.throttles import (
    EmailVerificationEmailThrottle,
    EmailVerificationIPThrottle,
    EmailVerificationRateLimited,
)


class EmailVerificationThrottleMixin:
    permission_classes = [IsAuthenticated]
    throttle_classes = [EmailVerificationIPThrottle, EmailVerificationEmailThrottle]

    def throttled(self, request, wait):
        raise EmailVerificationRateLimited(wait=wait, request=request)


class RequestEmailVerificationView(APIView):
    """Request the email-verification email.

    Two modes:

    - **Public (by email):** pass ``email`` in the body. New accounts are
      unverified and cannot obtain a session, so a registration-time dispatch
      failure or a missed email would otherwise be unrecoverable. The response
      is a generic ``202`` whether or not an unverified account owns the
      address (anti-enumeration); already-verified addresses are skipped.
    - **Authenticated:** no body needed — verifies the session user's address.
    """

    permission_classes = [AllowAny]
    throttle_classes = [EmailVerificationIPThrottle, EmailVerificationEmailThrottle]

    def throttled(self, request, wait):
        raise EmailVerificationRateLimited(wait=wait, request=request)

    def post(self, request):
        email_value = str(request.data.get("email", "") or "").strip().lower()
        if email_value:
            try:
                get_request_email_verification_by_email_use_case().execute(
                    email=Email(email_value)
                )
            except (InvalidEmailError, ValueError):
                # ValueError covers a missing/misconfigured FRONTEND_URL, which
                # the sender surfaces when it builds the verification link.
                return api_error(
                    code="email_verification_request_failed",
                    message="Unable to request email verification.",
                    status=status.HTTP_400_BAD_REQUEST,
                    request=request,
                )
            return api_success(
                code="email_verification_requested",
                message="Email verification sent.",
                data={},
                status=status.HTTP_202_ACCEPTED,
                request=request,
            )

        if not getattr(request.user, "is_authenticated", False):
            return api_error(
                code="email_verification_request_failed",
                message="Unable to request email verification.",
                status=status.HTTP_400_BAD_REQUEST,
                request=request,
            )
        try:
            result = get_request_email_verification_use_case().execute(
                user_id=request.user.id
            )
        except (UserNotFoundError, ValueError):
            return api_error(
                code="email_verification_request_failed",
                message="Unable to request email verification.",
                status=status.HTTP_400_BAD_REQUEST,
                request=request,
            )
        return api_success(
            code="email_verification_requested",
            message="Email verification sent.",
            data={"challenge_id": result.challenge_id},
            status=status.HTTP_202_ACCEPTED,
            request=request,
        )


class ResendEmailVerificationView(EmailVerificationThrottleMixin, APIView):
    def post(self, request, challenge_id):
        try:
            get_resend_email_verification_use_case().execute(
                challenge_id=uuid.UUID(str(challenge_id)),
                user_id=request.user.id,
            )
        except VerificationResendTooSoon:
            return api_error(
                code="email_verification_resend_too_soon",
                message="Please wait before requesting another verification email.",
                status=status.HTTP_429_TOO_MANY_REQUESTS,
                request=request,
            )
        except (UserNotFoundError, ValueError):
            return api_error(
                code="email_verification_not_found",
                message="Verification challenge not found.",
                status=status.HTTP_404_NOT_FOUND,
                request=request,
            )
        return api_success(
            code="email_verification_resent",
            message="Email verification resent.",
            data={},
            status=status.HTTP_202_ACCEPTED,
            request=request,
        )


class VerifyEmailView(APIView):
    """Public endpoint that completes email verification from the emailed token.

    Accounts register as ``PENDING_VERIFICATION`` (``is_verified=False``) and
    the login policy denies unverified accounts, so this endpoint must be
    reachable without an authenticated session — otherwise a new user could
    never verify and never log in. The signed token is accepted either in a
    POST JSON body (``{"token": "..."}``) or a GET query string
    (``?token=...``) so both the SPA and a plain email link can complete the
    flow.
    """

    permission_classes = [AllowAny]
    throttle_classes = [EmailVerificationIPThrottle]

    def throttled(self, request, wait):
        raise EmailVerificationRateLimited(wait=wait, request=request)

    def post(self, request):
        return self._verify_email(request)

    def get(self, request):
        return self._verify_email(request)

    def _verify_email(self, request):
        token = str(
            request.data.get("token") or request.query_params.get("token") or ""
        ).strip()
        if not token:
            return api_error(
                code="email_verification_invalid",
                message="This verification link is invalid or incomplete.",
                status=status.HTTP_400_BAD_REQUEST,
                request=request,
            )
        try:
            get_command_handlers().verify_email(
                VerifyEmailCommand(verification_token=EmailVerificationToken(token))
            )
        except (InvalidCredentialsError, UserNotFoundError):
            return api_error(
                code="email_verification_invalid",
                message="This verification link has expired or is invalid.",
                status=status.HTTP_400_BAD_REQUEST,
                request=request,
            )
        return api_success(
            code="email_verified",
            message="Email verified successfully.",
            data={"verified": True},
            status=status.HTTP_200_OK,
            request=request,
        )
