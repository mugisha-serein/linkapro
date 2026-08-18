# Identity Authentication Audit — Verified Evidence

Scope: password authentication, password-reset lifecycle, email verification,
MFA (enrollment, verification, recovery, replacement, lockout,
re-authentication), and OAuth/OIDC (state, nonce, redirect URI, issuer,
audience, signature, expiry, linking/unlinking, duplicate-account protection).

Each row cites the authoritative code path. "Verified" means covered by the
passing automated tests listed at the bottom; "Implemented this pass" means
the gap was closed during this audit (with its own new tests).

---

## 1. Password authentication

| Checklist item | Status | Evidence |
|---|---|---|
| Hashing algorithm + params | Verified | `infrastructure/identity/shared/security_primitives.py` (Django PBKDF2 `make_password`) |
| Never stored/logged in plaintext | Verified | `domain/identity/credentials/plain_password.py`, `password_hash.py` (repr-masked) |
| Max password length | Verified | `domain/identity/credentials/password_policy.py` (128 chars) |
| Min password length (OWASP length-first) | Verified | `domain/identity/credentials/password_policy.py` (12 chars, no composition rules), `interface/settings/base.py` Django validators, `interface/identity/shared/serializers.py` |
| Breached / common-password detection | Verified | `domain/identity/credentials/password_policy.py` (curated list + alnum normalization), `CommonPasswordValidator` |
| Password change | Verified | `application/identity/credentials/change_password.py` (current-password check, policy, history) |
| Password history (justified) | Verified | `domain/identity/credentials/password_history.py` (5 entries, used on change/reset) |
| Password reset | Verified | `application/identity/recovery/request_password_reset.py`, `reset_password.py` |

## 2. Password-reset lifecycle

| Checklist item | Status | Evidence |
|---|---|---|
| Token entropy | Verified | `infrastructure/identity/jwt_token_service.py` (secrets-backed JWT) + `domain/identity/recovery/password_reset_token.py` (HMAC token hash) |
| Token expiry | Verified | `PASSWORD_RESET_TIMEOUT` (1h) in `interface/settings/base.py`; `expires_at` on `PasswordResetToken`; `ensure_token_can_be_used` in `domain/identity/recovery/password_reset_policy.py` |
| Token single-use | Verified | ACTIVE→USED via `PasswordReset.consume_token` + `persist_used_token`; `revoke_other_active_tokens`; `select_for_update` in `DjangoPasswordResetGateway` |
| Invalidation after success | Verified | `ResetPasswordCommandHandler` → `RevokeAllSessionsUseCase` + `auth_token_version` rotation (`User.change_password`) |
| Enumeration resistance | Verified | Generic "Invalid or expired reset token" everywhere; `RequestPasswordResetUseCase` returns the same result for missing/inactive; `NO_ACTIVE_ACCOUNT_REASON` only for internal telemetry |
| Rate limiting | Verified | `forgot_password_ip/email` + `reset_password_ip/token` throttles in `interface/settings/base.py`, views in `interface/identity/views/auth.py`/`password.py` |

## 3. Email verification & email changes

| Checklist item | Status | Evidence |
|---|---|---|
| `email_unverified → email_verified` | Verified | `User.mark_verified`, `AccountStatusPolicy` transitions, `Identity.email_verified` |
| Verification token entropy | Verified | `domain/identity/verification/verification_code.py` (secrets-backed, HMAC-peppered) |
| Expiry | Verified | Challenge TTL + `EMAIL_VERIFICATION_TIMEOUT` (3d) |
| One-time use | Verified | Challenge consumed on success (`VerifyEmailUseCase`) |
| Resend throttling | Verified | `VerificationResendPolicy` + `email_verification_ip/email` throttles |
| Changing email + confirm new address | Verified | `application/identity/account/change_email.py`, `POST /change-email`, purpose-checked `EMAIL_CHANGE` challenge |
| Notification to old address | Verified | `email_changed_confirmation` + `email_change_verification` in `tasks/identity_domain_events.py` |
| Session invalidation after change | Verified | `change_email` rotates `auth_token_version`; outbox revokes sessions |

## 4. MFA

| Checklist item | Status | Evidence |
|---|---|---|
| Enrollment | Verified | `BeginMfaEnrollmentUseCase` / `ConfirmMfaEnrollmentUseCase` (+ replay store) |
| Verification | Verified | `CompleteMfaLoginUseCase` (TOTP + recovery code, challenge TTL/attempts) |
| Disable | Verified | `DisableMfaUseCase` — step-up required (`StepUpRequiredError`), secret cleared, sessions revoked |
| Recovery codes | Verified | `GenerateRecoveryCodesUseCase` / `RegenerateRecoveryCodesUseCase` / `ConsumeRecoveryCodeUseCase` — step-up gated, single-use, HMAC-hashed, atomic replace |
| **Authenticator replacement** | **Implemented this pass** | New `User.replace_two_factor` mutator + `UserTwoFactorReplaced` event; `VerifyTwoFactorSetupCommand.step_up_verified`; `ConfirmMfaEnrollmentUseCase` requires step-up before replacing; rotates `auth_token_version`; `two_factor_replaced_confirmation` notification; session revocation via outbox |
| Suspicious MFA attempts / lockout | Verified | `MFA_FAILURE_LOCKOUT_*` in settings, `is_mfa_locked_out`/`record_mfa_failure` in `interface/identity/throttles.py`, persisted `AuthenticationAttempt` records |
| Re-authentication before MFA changes | Verified | `StepUpAccessView` (`POST /step-up`), `_require_step_up` on disable/recovery-code endpoints; fresh TOTP login confers `step_up` claim, recovery-code login does not |
| Notification when MFA changes | Verified | `two_factor_enabled/disabled/replaced_confirmation` templates via `application/notifications/event_map.py` |

## 5. OAuth / OIDC (Google)

| Checklist item | Status | Evidence |
|---|---|---|
| Authorization-code flow | Verified | `GoogleOAuthAdapter.exchange_code` (POST `/token`, `grant_type=authorization_code`) |
| State validation | Verified | `application/identity/shared/oauth_state.py` — HMAC-signed state, cookie-bound nonce, server-side cache, single-use consume |
| **Nonce validation** | **Implemented this pass** | `build_auth_url(state, nonce)` sends the OpenID `nonce`; `GoogleCallbackView` passes the state nonce into `build_login_command`; `_validate_id_token` requires the id_token `nonce` claim to match (constant-time compare) |
| Redirect URI allow-list | Verified | Single configured `GOOGLE_REDIRECT_URI` + HTTPS-in-production enforcement + guard against misconfiguring Google's auth URL |
| Issuer validation | Verified | `VALID_ISSUERS` check in `_validate_id_token` |
| Audience validation | Verified | pyjwt `audience=GOOGLE_CLIENT_ID` (+ `azp` check when present) |
| **ID-token signature validation** | **Implemented this pass** | Local verification against Google's published JWKS (`https://www.googleapis.com/oauth2/v3/certs`, cached 5 min): RS256 only, `kid`-matched key, `exp`/`aud`/`iss`/`sub` required. Replaces the previous delegated tokeninfo endpoint check |
| Token expiry | Verified | `exp` enforced by pyjwt (`ExpiredSignatureError` → fail closed) |
| Account linking / step-up | Verified | `OAuthLinkingPolicy`: auto-link only on explicitly verified provider email; password accounts require password step-up (`OAuthAccountLinkRequiresConfirmation` → `PendingOAuthLink` grant) |
| Duplicate-account protection | Verified | `RELINK_PROVIDER_IDENTITY` requires step-up (`OAuthRelinkRequiresStepUp`); cross-account relink fails closed |
| Unlinking Google | Verified | `UnlinkOAuthProviderUseCase` — refuses to remove the only authentication method |
| Google email change | Verified | `User.reconcile_email` on login (trusted verified claim only), `UserEmailChanged` event |
| Account-takeover prevention | Verified | Fail-closed email-verification claims on both signup and auto-link paths |

---

## Tests run (this audit)

- `tests/infrastructure/identity/test_google_oauth_adapter.py` — rewritten: 17 tests exercising local JWKS signature verification, audience/issuer/expiry/nonce mismatches, wrong algorithm, unknown signing key, JWKS caching, plus the pre-existing userinfo fail-closed tests.
- `tests/interface/identity/test_google_oauth_views.py` — nonce passed through the login/callback views.
- `tests/application/identity/mfa/test_mfa_enrollment_use_cases.py` — +2: replacement requires step-up; step-up replacement records `UserTwoFactorReplaced` and rotates the token version.
- `tests/interface/identity/test_2fa.py` — +2 view tests: replacing an enrolled authenticator returns 403 without step-up; succeeds with step-up.
- `tests/domain/identity/test_entities.py` / `test_events.py` — +2 domain tests for the `replace_two_factor` mutator and the event's secret-free field contract.
- `tests/application/notifications/test_ports.py`, `tests/interface/test_notification_outbox_enqueues.py` — replacement notification mapping + enqueue.

Full suite result: **1639 passed, 1 skipped; 73 failures — all in the vendors/governance domain, verified pre-existing on a clean `HEAD` worktree (identical failure list), unrelated to identity**.

## Known remaining gap

- **`SecurityEvent` is not persisted.** `domain/identity/security/security_event.py` defines a complete audit-event model (types, severities, `severity_for`) but nothing writes it — there is no repository or table. Suspicious-attempt visibility currently comes from persisted `AuthenticationAttempt` records (lockout), DRF throttles, and structured logs. Wiring `SecurityEvent` end-to-end (repository + emission from mutators and auth failure paths, including a new `MFA_REPLACED` type) is recommended follow-up work.
