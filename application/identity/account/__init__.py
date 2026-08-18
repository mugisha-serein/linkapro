"""Account-focused identity application use cases."""

from .change_email import ChangeEmailResult, ChangeEmailUseCase
from .change_email_command import ChangeEmailCommand
from .deactivate_account import DeactivateAccountUseCase
from .deactivate_account_command import DeactivateUserCommand
from .register_account import RegisterAccountUseCase
from .register_account_command import RegisterUserCommand
from .update_profile import UpdateAccountProfileUseCase
from .update_profile_command import UpdateProfileCommand

__all__ = [
    "ChangeEmailCommand",
    "ChangeEmailResult",
    "ChangeEmailUseCase",
    "DeactivateAccountUseCase",
    "DeactivateUserCommand",
    "RegisterAccountUseCase",
    "RegisterUserCommand",
    "UpdateAccountProfileUseCase",
    "UpdateProfileCommand",
]
