"""Rules for registering and removing authenticators."""

from collections.abc import Iterable

from .authenticator_errors import AuthenticatorAlreadyExists
from .authenticator_type import AuthenticatorType

# Only one instance of these authenticator types may exist per user — the
# password hash and the TOTP secret are singletons held by the aggregate.
_SINGLETON_TYPES = frozenset({AuthenticatorType.PASSWORD, AuthenticatorType.TOTP})


class AuthenticatorPolicy:
    """Pure rules for which authenticators a user may register."""

    @staticmethod
    def ensure_can_register(
        *,
        new_type: AuthenticatorType | str,
        existing_types: Iterable[AuthenticatorType | str],
    ) -> None:
        new_type = AuthenticatorType(new_type)
        existing = {AuthenticatorType(t) for t in existing_types}
        if new_type in _SINGLETON_TYPES and new_type in existing:
            raise AuthenticatorAlreadyExists(
                f"User already has a {new_type.value} authenticator"
            )

    @classmethod
    def can_register(
        cls,
        *,
        new_type: AuthenticatorType | str,
        existing_types: Iterable[AuthenticatorType | str],
    ) -> bool:
        try:
            cls.ensure_can_register(
                new_type=new_type,
                existing_types=existing_types,
            )
        except AuthenticatorAlreadyExists:
            return False
        return True
