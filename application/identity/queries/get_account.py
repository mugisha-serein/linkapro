"""Read an identity account by ID."""

import uuid
from dataclasses import dataclass

from application.identity.dtos import UserDTO
from application.identity.shared.mappers import to_user_dto
from application.identity.shared.ports import AccountRepository


@dataclass(frozen=True)
class GetUserByIdQuery:
    user_id: uuid.UUID


class GetAccountQueryUseCase:
    def __init__(self, *, account_repository: AccountRepository) -> None:
        self.account_repository = account_repository

    def execute(self, query: GetUserByIdQuery) -> UserDTO | None:
        user = self.account_repository.get_by_id(query.user_id)
        if not user:
            return None
        return to_user_dto(user)

    def get_user_by_id(self, query: GetUserByIdQuery) -> UserDTO | None:
        return self.execute(query)


__all__ = ["GetAccountQueryUseCase", "GetUserByIdQuery"]
