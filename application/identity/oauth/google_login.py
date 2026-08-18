from dataclasses import dataclass, field

from application.identity.authentication import (
    AuthenticatedSessionIssuer,
    AuthenticationStatus,
)
from application.identity.errors import (
    EmailVerificationRequiredError,
    OAuthAccountLinkRequiresConfirmation,
    OAuthRelinkRequiresStepUp,
)
from application.identity.oauth.google_login_command import GoogleLoginCommand
from application.identity.shared.mappers import session_bootstrap_payload
from application.identity.shared.ports import (
    Clock,
    IdentityUnitOfWork,
    IdGenerator,
)
from domain.identity.account import User
from domain.identity.oauth import (
    OAuthLinkingAction,
    OAuthLinkingPolicy,
    OAuthToken,
)


@dataclass(frozen=True)
class GoogleLoginResult:
    requires_2fa: bool
    temp_token: str | None = field(default=None, repr=False)
    access: str | None = field(default=None, repr=False)
    refresh: str | None = field(default=None, repr=False)
    bootstrap_user: dict | None = None


class GoogleLoginUseCase:
    def __init__(
        self,
        user_repo,
        oauth_repo,
        token_service,
        session_store,
        event_dispatcher,
        clock: Clock,
        id_generator: IdGenerator,
        unit_of_work: IdentityUnitOfWork,
        mfa_challenge_repository=None,
        mfa_policy=None,
    ):
        self.user_repo = user_repo
        self.oauth_repo = oauth_repo
        self.token_service = token_service
        self.session_store = session_store
        self.event_dispatcher = event_dispatcher
        self.clock = clock
        self.id_generator = id_generator
        self.unit_of_work = unit_of_work
        self.session_issuer = AuthenticatedSessionIssuer(
            token_service,
            session_store,
            mfa_challenge_repository=mfa_challenge_repository,
            mfa_policy=mfa_policy,
        )

    def _dispatch_events(self, events) -> None:
        for event in events:
            self.event_dispatcher.dispatch(event)

    def execute(self, cmd: GoogleLoginCommand) -> GoogleLoginResult:
        with self.unit_of_work as unit_of_work:
            result, verification_required = self._execute(cmd)
            unit_of_work.commit()
        if verification_required:
            # A fresh unverified signup's registration (account, OAuth identity
            # and tokens) was committed above so the user can verify the email
            # and complete sign-in; the boundary still receives the deferred-
            # login signal as an exception so the existing view contract is
            # unchanged.
            raise EmailVerificationRequiredError(
                f"Authentication failed: {AuthenticationStatus.EMAIL_VERIFICATION_REQUIRED.value}"
            )
        # ``verification_required`` is only True when ``_execute`` returned no
        # result (and vice versa), so this narrowing is safe by construction.
        assert result is not None
        return result

    def _execute(
        self, cmd: GoogleLoginCommand
    ) -> tuple[GoogleLoginResult | None, bool]:
        identity = cmd.identity
        provider_user_id = identity.provider_user_id.strip()
        if not provider_user_id:
            raise ValueError("Google user data missing required fields")

        user = self.user_repo.get_by_email(identity.email)
        provider_identity_link = self.oauth_repo.get_by_provider_and_user(
            identity.provider, provider_user_id
        )
        existing_user_link = (
            self.oauth_repo.get_by_user_and_provider(user.id, identity.provider)
            if user
            else None
        )
        linking_decision = OAuthLinkingPolicy().decide(
            provider=identity.provider,
            provider_user_id=provider_user_id,
            account=user,
            provider_identity_link=provider_identity_link,
            existing_account_link=existing_user_link,
            provider_email_verified=identity.email_verified,
        )
        linked_now = False
        account_created = False
        oauth_token_to_save = None
        now = self.clock.now()
        # Events are collected across the flow and published through a single
        # dispatch site once the outcome is decided (register -> link -> login
        # order is preserved by pull order). A failed/rolled-back unit of work
        # never publishes anything.
        pending_events: list = []

        if linking_decision.action is OAuthLinkingAction.CREATE_ACCOUNT:
            # Fail closed on the provider's email-verification claim: only an
            # explicitly verified email may skip the PENDING_VERIFICATION gate.
            # ``OAuthLinkingPolicy`` computes ``provider_email_verification_trusted``
            # (False when the claim is missing/unverifiable), and it must drive
            # the new account's initial status — otherwise an unverified Google
            # identity would create a fully verified account, bypassing the
            # email-verification invariant the rest of the module upholds.
            new_user = User.register_new(
                id=self.id_generator.new_id(),
                email=identity.email,
                password_hash=None,
                first_name=identity.first_name,
                last_name=identity.last_name,
                role=cmd.signup_role,
                is_verified=linking_decision.provider_email_verification_trusted,
                now=now,
            )
            user = self.user_repo.save(new_user)
            pending_events.extend(new_user.pull_events())

            oauth_token = OAuthToken(
                id=self.id_generator.new_id(),
                user_id=user.id,
                provider=identity.provider,
                provider_user_id=provider_user_id,
                access_token=cmd.access_token,
                refresh_token=cmd.refresh_token,
                expires_at=cmd.expires_at,
            )
            self.oauth_repo.save(oauth_token)
            linked_now = True
            account_created = True
        else:
            if linking_decision.action is OAuthLinkingAction.RELINK_PROVIDER_IDENTITY:
                raise OAuthRelinkRequiresStepUp(
                    "OAuth relink requires step-up verification"
                )
            elif linking_decision.action is OAuthLinkingAction.UPDATE_EXISTING_LINK:
                self._update_oauth_token(
                    existing_user_link,
                    access_token=cmd.access_token,
                    refresh_token=cmd.refresh_token,
                    expires_at=cmd.expires_at,
                )
                oauth_token_to_save = existing_user_link
            elif linking_decision.action is OAuthLinkingAction.LINK_EXISTING_ACCOUNT:
                if (
                    linking_decision.step_up_required
                    and not cmd.step_up_password_verified
                ):
                    raise OAuthAccountLinkRequiresConfirmation(
                        "OAuth account linking requires password confirmation"
                    )
                # Fail closed on the provider's email-verification claim for
                # password-less auto-link (the sibling of the CREATE_ACCOUNT
                # guard above). The domain policy computes
                # ``can_existing_password_account_auto_link`` — True only when
                # the provider email is explicitly verified — and without this
                # guard any Google identity claiming a matching email (without
                # proof of verification) could bind itself to an existing
                # password-less account and gain a login path to it (account
                # takeover). Password-confirmed links are unaffected: they are
                # authorized by password knowledge, not by the email claim.
                if (
                    not linking_decision.step_up_required
                    and not linking_decision.can_existing_password_account_auto_link
                ):
                    raise EmailVerificationRequiredError(
                        "Google email verification claim is not trusted; "
                        "cannot auto-link a password-less account"
                    )
                oauth_token = provider_identity_link or OAuthToken(
                    id=self.id_generator.new_id(),
                    user_id=user.id,
                    provider=identity.provider,
                    provider_user_id=provider_user_id,
                    access_token=cmd.access_token,
                    refresh_token=cmd.refresh_token,
                    expires_at=cmd.expires_at,
                )
                self._update_oauth_token(
                    oauth_token,
                    access_token=cmd.access_token,
                    refresh_token=cmd.refresh_token,
                    expires_at=cmd.expires_at,
                )
                oauth_token_to_save = oauth_token
                linked_now = True

        if linked_now:
            user.link_oauth_provider(identity.provider, now=now)
            self.user_repo.save(user)
            pending_events.extend(user.pull_events())

        # Google email reconciliation: a linked Google identity's address is
        # authoritative (it was verified by the provider), so when it differs
        # from the account's stored email the account follows the provider.
        # The provider email claim must be explicitly trusted (fail closed),
        # and password-confirmed links are authorized by password knowledge
        # rather than the email claim — so we only reconcile for password-less
        # accounts or after step-up confirmation, mirroring the guard that
        # governs the link itself.
        if (
            user is not None
            and str(user.email).lower() != str(identity.email).lower()
            and OAuthLinkingPolicy.is_provider_email_verification_trusted(
                provider=identity.provider,
                provider_email_verified=identity.email_verified,
            )
            and (not user.password_hash or cmd.step_up_password_verified)
        ):
            user.reconcile_email(identity.email, now=now)
            self.user_repo.save(user)
            pending_events.extend(user.pull_events())

        decision = self.session_issuer.evaluate_oauth_login(user)
        if oauth_token_to_save and decision.status in (
            AuthenticationStatus.AUTHENTICATED,
            AuthenticationStatus.MFA_REQUIRED,
        ):
            self.oauth_repo.save(oauth_token_to_save)

        if decision.status is AuthenticationStatus.MFA_REQUIRED:
            self._dispatch_events(pending_events)
            return GoogleLoginResult(
                requires_2fa=True, temp_token=decision.temp_token
            ), False
        if decision.status is AuthenticationStatus.EMAIL_VERIFICATION_REQUIRED:
            # A fresh unverified signup (``account_created``) persists the
            # registration — account, OAuth identity and tokens — as part of
            # this attempt; publish its events now so they commit with it and
            # the user can verify the email and complete sign-in. Existing
            # unverified accounts persist nothing new, so there is nothing to
            # publish (and no link was written).
            if account_created:
                self._dispatch_events(pending_events)
            return None, True
        if decision.status is not AuthenticationStatus.AUTHENTICATED:
            raise ValueError(f"Authentication failed: {decision.status.value}")

        user.record_login(now=self.clock.now())
        self.user_repo.save(user)
        pending_events.extend(user.pull_events())
        self._dispatch_events(pending_events)
        return GoogleLoginResult(
            requires_2fa=False,
            access=decision.access_token,
            refresh=decision.refresh_token,
            bootstrap_user=decision.bootstrap_user or session_bootstrap_payload(user),
        ), False

    @staticmethod
    def _update_oauth_token(
        oauth_token: OAuthToken,
        access_token,
        refresh_token,
        expires_at,
    ) -> None:
        oauth_token.update_tokens(
            access_token=access_token,
            refresh_token=refresh_token,
            expires_at=expires_at,
        )
