"""Change the authenticated account's email identifier."""

import uuid
from dataclasses import dataclass
from typing import Protocol

from application.identity.account.change_email_command import ChangeEmailCommand
from application.identity.errors import (
    DuplicateUserError,
    InvalidCredentialsError,
    UserNotFoundError,
)
from application.identity.shared.ports import (
    AccountRepository,
    EmailVerificationSender,
    EventOutbox,
    IdentityUnitOfWork,
    PasswordHasher,
    VerificationChallengeRepository,
)
from domain.identity.shared import SecurityReason
from domain.identity.verification import (
    EmailVerificationToken,
    VerificationCode,
    VerificationPolicy,
    VerificationPurpose,
)


class EmailVerificationTokenIssuer(Protocol):
    def create_email_verification_token(
        self, user_id: str, challenge_id: str
    ) -> str: ...


@dataclass
class ChangeEmailResult:
    """Outcome of an email change.

    ``challenge_id`` lets the caller resend the new-address verification
    challenge through the standard resend flow.
    """

    challenge_id: str
    previous_email: str
    new_email: str


class ChangeEmailUseCase:
    def __init__(
        self,
        *,
        account_repository: AccountRepository,
        password_hasher: PasswordHasher,
        verification_challenge_repository: VerificationChallengeRepository,
        token_service: EmailVerificationTokenIssuer,
        email_verification_sender: EmailVerificationSender,
        event_outbox: EventOutbox,
        unit_of_work: IdentityUnitOfWork,
        verification_policy: VerificationPolicy | None = None,
        code_hmac_key: bytes | None = None,
    ) -> None:
        self.account_repository = account_repository
        self.password_hasher = password_hasher
        self.verification_challenge_repository = verification_challenge_repository
        self.token_service = token_service
        self.email_verification_sender = email_verification_sender
        self.event_outbox = event_outbox
        self.unit_of_work = unit_of_work
        # Fail-closed by default (mirrors the request/verify flows): a keyless
        # policy can never issue a challenge.
        self.verification_policy = verification_policy or VerificationPolicy(
            code_key=code_hmac_key
        )

    def execute(self, cmd: ChangeEmailCommand) -> ChangeEmailResult:
        user = self.account_repository.get_by_id(cmd.user_id)
        if not user:
            raise UserNotFoundError("User not found")

        if cmd.current_password is not None:
            if not user.password_hash or not self.password_hasher.verify(
                cmd.current_password,
                user.password_hash,
            ):
                # Keep timing consistent for password-less accounts (same
                # defense as change_password / step-up).
                if not user.password_hash:
                    self.password_hasher.verify_against_dummy(cmd.current_password)
                raise InvalidCredentialsError("Invalid credentials")
        elif user.password_hash:
            # The account has a password and the caller did not prove knowledge
            # of it — refuse the high-risk change rather than silently skipping
            # the check.
            raise InvalidCredentialsError("Invalid credentials")

        if cmd.new_email == user.email:
            return ChangeEmailResult(
                challenge_id="",
                previous_email=str(user.email),
                new_email=str(user.email),
            )

        existing = self.account_repository.get_by_email(cmd.new_email)
        if existing is not None:
            raise DuplicateUserError("User with this email already exists")

        previous_email = str(user.email)
        with self.unit_of_work as unit_of_work:
            challenge = self.verification_policy.issue_challenge(
                user_id=user.id,
                purpose=VerificationPurpose.EMAIL_CHANGE,
                code=VerificationCode(str(uuid.uuid4())),
            )
            self.verification_challenge_repository.save(challenge)

            user.change_email(
                cmd.new_email,
                reason=SecurityReason("user requested email change"),
                verification_challenge_id=challenge.id,
            )
            self.account_repository.save(user)

            token = EmailVerificationToken(
                self.token_service.create_email_verification_token(
                    str(user.id),
                    str(challenge.id),
                )
            )
            self.email_verification_sender.send_email_verification(
                to=str(user.email),
                token=token,
            )

            for event in challenge.pull_events():
                self.event_outbox.dispatch(event)
            for event in user.pull_events():
                self.event_outbox.dispatch(event)
            unit_of_work.commit()

        return ChangeEmailResult(
            challenge_id=str(challenge.id),
            previous_email=previous_email,
            new_email=str(user.email),
        )


__all__ = ["ChangeEmailResult", "ChangeEmailUseCase", "EmailVerificationTokenIssuer"]
