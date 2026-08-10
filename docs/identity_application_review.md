# Application Review: `application/identity`

**Scope:** `application/identity/**` — account, account_lockout, authentication, authorization, credentials, mfa, oauth, queries, recovery, sessions, shared (dtos/mappers/oauth_state/ports), verification.
**Date:** 2026-08-09
**Method:** manual read of every use case/command/DTO/port plus the wiring in `interface/identity/services.py` and the serializer boundary, cross-referenced with the domain layer (already reviewed in `identity_domain_review.md`).

---

## What is done well

- **Step-up is issued only after password proof** (`StepUpAccessUseCase`), and a **recovery-code MFA login deliberately does NOT grant `step_up`** (`CompleteMfaLoginUseCase`) while a live TOTP code does — leaked recovery codes can't drive MFA management.
- **Refresh rotation is replay-safe** — the reuse decision (`SessionPolicy.evaluate_refresh_rotation`) is checked against blacklist, family revocation, user-session revocation and the live `auth_token_version` *before* a rotated pair is issued, and the presented token/family are blacklisted even on denial (`apply_refresh_decision` runs before the `allowed` check).
- **Fail-closed OAuth flows** — `ConfirmOAuthLinkUseCase` re-derives the linking decision at confirmation time; `GoogleLoginUseCase` refuses `RELINK_PROVIDER_IDENTITY` and requires password confirmation for `LINK_EXISTING_ACCOUNT`; the public command can never set `step_up_password_verified` itself.
- **Enumeration-resistant recovery** — identical messages for every reset/verification failure; reset revokes other active tokens and rotates all sessions.
- **Lockout counters are keyed consistently** and clear on success; timing-safe dummy verification is used for unknown users, password-less step-up, and missing OAuth-link accounts (with one exception, S6).
- **OAuth `state` is a strong triple-check** — HMAC-signed payload + HttpOnly cookie nonce + single-use server cache with constant-time compares.
- **Session revocation is per-family + per-session** and account status changes rotate `auth_token_version`, so even a failed session-revoke leaves refresh blocked by the version check.

---

## Security findings

### S1 — Passwordless step-up issuer is dead code with a dangerous capability · *Medium* · ✅ FIXED
`application/identity/sessions/issue_step_up_token.py` + `interface/identity/services.py:344` — `IssueStepUpTokenUseCase` issued a `step_up` access token from **any** valid access token with **no password verification**. It was wired (`get_issue_step_up_token_use_case()`) but had **no view caller** — the views use the password-checking `StepUpAccessUseCase`. One `urls.py` line away from silently collapsing step-up (which guards MFA disable + recovery-code regeneration) into "hold any access token".

**Fix (2026-08-09):** `IssueStepUpTokenUseCase`, its export in `application/identity/sessions/__init__.py`, the `get_issue_step_up_token_use_case()` factory, and its test were deleted. The port method `issue_step_up_token` + `StepUpTokenRequest` remain — they are used by the password-checking `StepUpAccessUseCase`. Only one step-up issuance path exists now.

### S2 — Redis side effects inside DB units of work · *Low-Medium* · ✅ FIXED
`change_password.py`, `setup_password.py`, `reset_password.py` — each called `RevokeAllSessionsUseCase.execute()` (which writes family blacklists to Redis and revokes sessions in the DB) **inside** `with self.unit_of_work`. Redis writes cannot roll back: if a later step throws, the DB rolls back the password change but the Redis family blacklists persist — the user's refresh tokens are dead until they log in again (availability).

**Fix (2026-08-09):** `RevokeAllSessionsUseCase.execute()` now runs **after** `unit_of_work.commit()` in all three flows. A failed transaction never blacklists any family (no stranded tokens), and the `auth_token_version` rotation committed with the password remains the authoritative backstop if the post-commit revocation itself fails. This matches the deactivate/suspend flows, which already revoke after save.

### S3 — OAuth link grant consumption is a non-atomic check-then-delete · *Low-Medium* · ✅ FIXED
`confirm_oauth_link.py` — `link = pending_link_store.get(cmd.grant)` … then `pending_link_store.consume(cmd.grant)` only *after* re-running the whole Google login. Two concurrent confirmations of the same grant could both pass `get()` before either `consume()`s, and the password check is per-request — a double-submit could issue two logins for one grant.

**Fix (2026-08-09):** the store now exposes an atomic `take(grant)` (claim via `cache.add` — exactly one concurrent caller wins the payload; the claim key carries a short TTL as a crash guard, and the payload is deleted immediately after the read). `ConfirmOAuthLinkUseCase` verifies the password on a read-only `get()`, then atomically `take()`s the grant **before** re-running the Google login; a loser (double-submit / replay) sees a missing grant and fails closed with `OAuthLinkGrantInvalidError` — a grant is single-use by construction, and a wrong password never burns it.

### S4 — Admin account actions are not transactional · *Low-Medium* · ✅ FIXED
`authorization/_account_administration.py` + `suspend/restore/reactivate/unlock/deactivate/assign_role` — none of these use cases wrapped `save_and_dispatch` in a `IdentityUnitOfWork` (the wiring in `services.py` passed no unit of work), so the account save, the outbox insert, and the (in suspend/deactivate) session revocation were three independent writes.

**Fix (2026-08-09):** all six use cases (`AssignRoleUseCase`, `SuspendAccountUseCase`, `ReactivateAccountUseCase`, `RestoreAccountUseCase`, `UnlockAccountUseCase`, `DeactivateAccountUseCase`) now take a required `IdentityUnitOfWork` and wrap the aggregate mutation + `save_and_dispatch` in `with self.unit_of_work: ... commit()`. The facade and every `get_*_use_case()` factory in `services.py` wire `DjangoIdentityUnitOfWork()`. Session revocation (suspend/deactivate) stays a **post-commit** side effect (per the S2 fix), so a failed transaction neither saves the change nor blacklists any token family. Application tests assert commit/rollback on all six, plus rollback tests and a new interface-level suspend rollback test.

### S5 — Step-up enforcement lives only in the view layer · *Low-Medium* · ✅ FIXED
`DisableMfaUseCase`, `GenerateRecoveryCodesUseCase`, `RegenerateRecoveryCodesUseCase` contained no step-up check; the gate was `_require_step_up` in `interface/identity/views/security.py`. Any new caller (task, script, another view) could bypass MFA-disabling protection.

**Fix (2026-08-09):** the protection is now part of the use case contract. `DisableMfaCommand`, `GenerateRecoveryCodesCommand`, and `RegenerateRecoveryCodesCommand` carry a fail-closed `step_up_verified: bool = False` flag (the same pattern as `GoogleLoginCommand.step_up_password_verified`), and each use case raises the new `StepUpRequiredError` when it is not set — before touching any repository. The views derive the flag from the verified token claim (`_has_step_up`) and pass it through the serializer command builders, so the view gate and the use case precondition both apply (defense in depth). Regenerate propagates `step_up_verified=True` into the inner generate call; a failed precondition never clears existing codes.

### S6 — `change_password` timing oracle for password-less accounts · *Low* · ✅ FIXED
`credentials/change_password.py:35` — `if not user.password_hash or not self.password_hasher.verify(...)` short-circuited when the hash is missing, so password-less accounts responded measurably faster than password accounts. `step_up_access.py` and `confirm_oauth_link.py` already call `verify_against_dummy` on this path.

**Fix (2026-08-09):** `ChangePasswordUseCase` now calls `password_hasher.verify_against_dummy(cmd.current_password)` when `user.password_hash` is None before raising `InvalidCredentialsError`, matching the established pattern — the response time no longer reveals whether the account has a password. New test `test_change_password_runs_dummy_verify_for_passwordless_account` pins the dummy call.

### S7 — Registration's password policy is enforced only at the serializer · *Low* · ✅ FIXED
`RegisterAccountUseCase` never called `PasswordPolicy.validate` — the check lived in `RegisterSerializer.validate_password` (which also applies Django's separate `validate_password` common-password list). Change/setup/reset enforce the domain policy in their use cases, so enforcement was split across two boundaries, and any direct use-case caller (tests, scripts, future OAuth-with-password flow) bypassed both.

**Fix (2026-08-09):** `RegisterAccountUseCase` now calls `PasswordPolicy.validate(cmd.plain_password, email=str(cmd.email))` at the top of `execute()` — before any repository/hasher write — matching change/setup/reset. The serializer keeps its own checks (including Django's `validate_password`) as a boundary-level defense-in-depth layer; the **domain `PasswordPolicy` is the canonical common-password list** for the application layer, and Django's validators remain an extra boundary check at the registration serializer. A side benefit: validating the password *before* the duplicate-email lookup means a weak password no longer leaks email existence via `DuplicateUserError`. New tests pin weak-password and email-local-part rejection at the use-case layer with no writes.

### S8 — Failure-path events are silently dropped · *Low* · ✅ FIXED
`verification/verify_email.py:58-60` — on `VerificationAttemptsExhausted / VerificationChallengeConsumed / VerificationExpired` the challenge is `save()`d but its `pull_events()` are never dispatched, so expiry/attempt events vanish on the failure path (the success path dispatches them). `GoogleLoginUseCase` also dispatched at three inline points (`_dispatch_recorded_events(user)` after register, link, and login), making it easy to miss a branch.

**Fix (2026-08-09):** `VerifyEmailUseCase` now dispatches `challenge.pull_events()` on the failure path too (e.g. a `VerificationChallengeExpired` recorded by `ensure_usable` is published even though verification fails). `GoogleLoginUseCase` collects pending events across the whole flow (`register -> link -> login`, order preserved by pull order) and publishes them through a **single** `_dispatch_events()` call after the outcome is decided — a failed/rolled-back unit of work publishes nothing, and a new test asserts exactly `UserRegistered`, `UserOAuthLinked`, `UserLoggedIn` in that order. New tests cover both changes.

---

## Tangled & mixed functions

### T1 — `AuthenticatedSessionIssuer` is a god collaborator · *Medium* · ✅ FIXED
`authentication/authenticated_session_issuer.py` — one class performed password evaluation, OAuth evaluation, rejection mapping, MFA challenge issuance, temp-token creation, and full access/refresh/session issuance. It also imported and re-exported `AuthenticationStatus`/`AuthenticationDecision`, which application consumers treat as the canonical vocabulary.

**Fix (2026-08-09):** the class is split into two focused collaborators, each independently testable:
- **`LoginEvaluator`** (`login_evaluator.py`) — owns the *decision* half: `evaluate_password_login`, `evaluate_oauth_login`, and `rejection_decision` (eligibility policy consultation + wire-status mapping).
- **`TokenSessionIssuer`** (`token_session_issuer.py`) — owns the *issuance* half: `issue_authenticated_login`, `finalize_login` (MFA challenge + temp token, or the authenticated pair), and `_issue_authenticated_tokens` (session + access/refresh, with the `step_up` claim).
`AuthenticationStatus` moved to its own module (`authentication_status.py`); `AuthenticatedSessionIssuer` remains as a thin composition facade over both collaborators so `services.py`, `GoogleLoginUseCase`, and every existing call site/tests work unchanged. New tests: `test_login_evaluator.py`, `test_token_session_issuer.py`, `test_session_issuer_facade.py`.

### T2 — `AuthenticationStatus` carries near-dead statuses · *Low* · ✅ FIXED
`PROFILE_JOIN_FAILED` was set nowhere in the current flows; `ROLE_CHECK_FAILED` was produced only by the login use case's defensive `hasattr(user, "role")` guard (a shape check that belongs in the repository/rehydrator, not the auth flow). `evaluate_password_login` itself yields only PASSWORD_MISMATCH / SOCIAL_LOGIN_ONLY / LOCKED / INACTIVE. Dead vocabulary invited confusion between app statuses and domain statuses.

**Fix (2026-08-09):** audited every producer/consumer of `AuthenticationStatus` and deleted the two unreachable values (`PROFILE_JOIN_FAILED`, `ROLE_CHECK_FAILED`) from `authentication_status.py`, from the login use case's invalid-credentials set, and from both `views/auth.py` mappings (`_auth_error_contract`, `_auth_failure_event`). The role-shape guard moved to the persistence boundary: `DjangoUserRepository._to_domain` now fails closed with `ValueError("User <id> has no valid role; refusing to rehydrate")` for a role-less/invalid-role row (the role column is non-null with choices, so such a row is corrupt data) — the auth flow never sees a shapeless user. New tests: rehydrator fail-closed test in `test_django_user_repository.py` and a closed-set audit test in `test_login_evaluator.py` pinning the 10 remaining live statuses.

### T3 — ~~Account-administration authorization piggybacks on `RoleAssignmentPolicy`~~ · *Low-Medium* · ✅ FIXED
`authorization/_account_administration.py` — `load_authorized_account_administration_context` authorizes suspend/restore/reactivate/unlock/deactivate by calling `ensure_can_assign(RoleAssignmentContext(..., new_role=current_role))` — a **no-op role assignment** used as a generic admin gate. Any change to role-assignment rules (e.g. self-service role rules) silently changes who can suspend accounts. The policy's name, errors (`RoleAssignmentRequiresActor`, `RoleAssignmentDenied`) and semantics don't match the operation being authorized.
> Fix: new `AccountAdministrationPolicy` (`can_administer_account`/`ensure_can_administer`) gated by a dedicated `Permission.ADMINISTER_ACCOUNT` (granted to ADMIN in `ROLE_PERMISSIONS`), with purpose-built errors `AccountAdministrationDenied`/`AccountAdministrationRequiresActor`. The five lifecycle use cases (suspend/restore/reactivate/unlock/deactivate) inject it; `AssignRoleUseCase` now uses a separate `load_authorized_role_assignment_context` that forwards the **real** `new_role` to `RoleAssignmentPolicy` (the old shared loader hardcoded `new_role=current_role`, bypassing escalation/self-assignment checks at the application boundary — the aggregate's own check was the only backstop).

### T4 — ~~Duplicated mapping + dead DTO aliases~~ · *Low* · ✅ FIXED
`shared/mappers.py` has three near-identical builders (`to_account_dto`, `to_session_bootstrap`, `session_bootstrap_payload_from_values`) that can drift — one already uses `getattr(user, "auth_token_version", 0)` while the others access the field directly. `dtos.py` defines `AuthenticationResultDTO`, `TwoFactorChallengeDTO`, `UserDTO = AccountDTO`, `SessionBootstrapDTO = SessionBootstrap`, and `to_user_dto = to_account_dto` — several appear unused.
> Fix: `mappers.py` now has a single `_account_field_table(user)` source of truth consumed by all three builders (and `_session_bootstrap_from_table` shared by `to_session_bootstrap` + `session_bootstrap_payload_from_values`, which now flows through `SessionBootstrap.to_dict()`), with consistent direct `user.auth_token_version` access — the `getattr(..., 0)` fallback is gone. Deleted dead DTOs `AuthenticationResultDTO`, `TwoFactorChallengeDTO`, `SessionBootstrapDTO`; kept the used aliases `UserDTO = AccountDTO` and `to_user_dto = to_account_dto`; repr test updated to drop the deleted-DTO assertions.

### T5 — Two step-up issuers · *Low* · ✅ FIXED
`IssueStepUpTokenUseCase` (dead, passwordless — see S1) vs `StepUpAccessUseCase` (live, password-checked) exposed the same capability under two names. Resolved by deleting the dead issuer (S1) — only `StepUpAccessUseCase` remains.

### T6 — ~~Recovery-code flows lack atomicity and an MFA-state guard~~ · *Low* · ✅ FIXED
`mfa/regenerate_recovery_codes.py` — `clear_for_user()` then `generate` are two operations with no unit of work: a failure between them leaves the user with zero codes. Neither generate nor regenerate checks `two_factor_enabled`, so codes can be minted for accounts with no MFA.
> Fix: the redundant `clear_for_user()` before `generate` is gone — `replace_for_user` already swaps the whole set in a single atomic write (Redis-backed in production), so there is no longer any window with zero codes that a DB transaction couldn't protect anyway. Both flows now take an `IdentityUnitOfWork` and are shaped like the other credential flows; both load the user and raise the new `MfaNotEnabledError` when `two_factor_enabled` is false (views map it to a 400 `mfa_not_enabled`).

### T7 — ~~`IdentityCommandFacade` + `services.py` duplicate wiring~~ · *Low* · ✅ FIXED
`interface/identity/services.py` builds every use case *and* wraps them in `IdentityCommandFacade`; several `get_*_use_case()` factories exist alongside facade methods doing the same calls. Two places to keep in sync (they already diverge: the facade's set differs from the `get_*` factory set).
> Fix: `get_command_handlers()` is now a pure composition — it calls the 14 `get_*_use_case()` factories (8 new ones were added: register_account, update_account_profile, deactivate_account, login_with_password, complete_mfa_login, begin_mfa_enrollment, confirm_mfa_enrollment, verify_email; shared `_account_lockout_service()` / `_session_issuer()` helpers keep the login + MFA wiring consistent). Each use case has exactly one construction site shared by the facade and the views.

### T8 — Keyless `VerificationPolicy` inside a verify flow · ✅ FIXED
`verification/verify_email.py` — `VerifyEmailUseCase` now accepts `verification_policy` / `code_hmac_key` injection mirroring `RequestEmailVerificationUseCase`; `get_verify_email_use_case()` in `interface/identity/services.py` wires the configured `verification_code_hmac_key()`. No code path can construct a keyless policy inside the verify flow anymore.

### T9 — `RequestPasswordResetUseCase` is a passthrough · ✅ FIXED
`recovery/request_password_reset.py` — the use case now owns the request-time decision through the `AccountRepository` port (normalize → does an active account exist?), matching the login/register/oauth pattern. The gateway is a pure delivery adapter keyed by `user_id`; the interface delivery function keeps only a defensive `is_active` re-check for the decision→delivery race. Rate limiting intentionally stays at the HTTP boundary (DRF throttles keyed on IP/email-hash) so the application never sees transport attributes; the docstring records why.

### T10 — `AuthenticationResult.status: object` · ✅ FIXED
`dtos.py` — `AuthenticationResult.status` is now annotated `AuthenticationStatus` (via a `TYPE_CHECKING` import, following the established cycle-avoiding convention). Every producer assigns an enum member and every consumer compares against one, so the annotation records the closed-set contract. (The `user` field remains `Optional[object]` — out of scope for this finding.)

---

## Follow-up prompts (copy-paste list)

All findings S1–S8 and T1–T10 are fixed (2026-08-09). No open items remain in this review.
