"""Register a new identity account."""

from application.identity.account.register_account_command import RegisterUserCommand
from application.identity.dtos import UserDTO
from application.identity.errors import DuplicateUserError
from application.identity.shared.mappers import to_user_dto
from application.identity.shared.ports import (
    Clock,
    EventOutbox,
    IdGenerator,
    IdentityUnitOfWork,
    AccountRepository,
    PasswordHasher,
)
from domain.identity.account import User
from domain.identity.credentials import PasswordHash, PasswordPolicy


class RegisterAccountUseCase:
    def __init__(
        self,
        *,
        account_repository: AccountRepository,
        password_hasher: PasswordHasher,
        event_outbox: EventOutbox,
        clock: Clock,
        id_generator: IdGenerator,
        unit_of_work: IdentityUnitOfWork,
    ) -> None:
        self.account_repository = account_repository
        self.password_hasher = password_hasher
        self.event_outbox = event_outbox
        self.clock = clock
        self.id_generator = id_generator
        self.unit_of_work = unit_of_work

    def execute(self, cmd: RegisterUserCommand) -> UserDTO:
        # Enforce the domain password policy in the same layer as the other
        # credential flows (change/setup/reset). The serializer also checks,
        # but a direct use-case caller must not bypass it.
        PasswordPolicy.validate(cmd.plain_password, email=str(cmd.email))
        with self.unit_of_work as unit_of_work:
            existing = self.account_repository.get_by_email(cmd.email)
            if existing:
                raise DuplicateUserError("User with this email already exists")

            hashed = self.password_hasher.hash(cmd.plain_password)
            user = User.register_new(
                id=self.id_generator.new_id(),
                email=cmd.email,
                password_hash=PasswordHash(hashed),
                first_name=cmd.first_name,
                last_name=cmd.last_name,
                role=cmd.role,
                now=self.clock.now(),
            )

            saved_user = self.account_repository.save(user)
            for event in user.pull_events():
                self.event_outbox.dispatch(event)
            result = to_user_dto(saved_user)
            unit_of_work.commit()
            return result


__all__ = ["RegisterAccountUseCase"]
