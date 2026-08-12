"""OAuth account-linking policy."""

from dataclasses import dataclass
from enum import Enum
from typing import Any

from .oauth_provider import OAuthProvider


class OAuthLinkingAction(str, Enum):
    CREATE_ACCOUNT = "create_account"
    LINK_EXISTING_ACCOUNT = "link_existing_account"
    RELINK_PROVIDER_IDENTITY = "relink_provider_identity"
    UPDATE_EXISTING_LINK = "update_existing_link"


@dataclass(frozen=True)
class OAuthLinkingDecision:
    action: OAuthLinkingAction
    provider_email_verification_trusted: bool
    can_existing_password_account_auto_link: bool
    step_up_required: bool
    provider_identity_owned_by_another_account: bool


class OAuthLinkingPolicy:
    def decide(
        self,
        *,
        provider: OAuthProvider,
        provider_user_id: str,
        account: Any | None,
        provider_identity_link: Any | None,
        existing_account_link: Any | None,
        provider_email_verified: bool | None,
    ) -> OAuthLinkingDecision:
        email_trusted = self.is_provider_email_verification_trusted(
            provider=provider,
            provider_email_verified=provider_email_verified,
        )

        if account is None:
            return OAuthLinkingDecision(
                action=OAuthLinkingAction.CREATE_ACCOUNT,
                provider_email_verification_trusted=email_trusted,
                can_existing_password_account_auto_link=False,
                step_up_required=False,
                provider_identity_owned_by_another_account=False,
            )

        if (
            existing_account_link
            and existing_account_link.provider_user_id != provider_user_id
        ):
            raise ValueError("Google identity does not match existing linked account")

        owned_by_other_account = bool(
            provider_identity_link and provider_identity_link.user_id != account.id
        )

        if owned_by_other_account:
            action = OAuthLinkingAction.RELINK_PROVIDER_IDENTITY
        elif existing_account_link:
            action = OAuthLinkingAction.UPDATE_EXISTING_LINK
        else:
            action = OAuthLinkingAction.LINK_EXISTING_ACCOUNT

        # Linking a brand-new provider identity to an account that already has
        # a password grants that identity a full login path to the account.
        # That must not happen on the strength of a verified provider email
        # alone; the account owner has to re-authenticate (step-up) first.
        step_up_required = action is OAuthLinkingAction.LINK_EXISTING_ACCOUNT and bool(
            account.password_hash
        )

        return OAuthLinkingDecision(
            action=action,
            provider_email_verification_trusted=email_trusted,
            can_existing_password_account_auto_link=(
                action is OAuthLinkingAction.LINK_EXISTING_ACCOUNT
                and not step_up_required
                and email_trusted
            ),
            step_up_required=step_up_required,
            provider_identity_owned_by_another_account=owned_by_other_account,
        )

    @staticmethod
    def is_provider_email_verification_trusted(
        *,
        provider: OAuthProvider,
        provider_email_verified: bool | None,
    ) -> bool:
        """Whether a provider-claimed email address may be trusted for linking.

        Fail closed: only an explicitly ``True`` claim is trusted. A missing
        claim (``None``) is indistinguishable from an unverifiable one and must
        never be the basis for auto-linking an account.
        """
        if provider is not OAuthProvider.GOOGLE:
            return False
        return provider_email_verified is True


__all__ = ["OAuthLinkingAction", "OAuthLinkingDecision", "OAuthLinkingPolicy"]
