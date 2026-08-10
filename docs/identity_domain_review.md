# Domain Review: `domain/identity`

**Scope:** `domain/identity/**` — account, authentication, authorization, credentials, mfa, oauth, recovery, sessions, shared, verification.
**Date:** 2026-08-09
**Last verified:** 2026-08-09 — every finding re-checked against the current code (post-S2). S1–S7 fixed, T1–T7 fixed; no open findings remain.
**Method:** manual read of every file in the package, cross-referenced with call sites in `application/` and `interface/`.

---

## What is done well

- **Fail-closed OAuth email trust** — `oauth_linking_policy.is_provider_email_verification_trusted` accepts only an explicit `True` claim.
- **Keyed verification-code digests** — `verification_code.py` uses HMAC-SHA256 with a required server-side pepper, constant-time compare, and a versioned prefix (legacy plain SHA-256 accepted only during rolling deploy).
- **Constant-time comparisons everywhere sensitive** — `RecoveryCode.matches` (`hmac.compare_digest`), code digests, lockout decisions.
- **Secrets are repr-safe** — `SecretValue`, `TOTPSecret`, `PasswordHash`, `PlainPassword`, `EmailVerificationToken` all mask `__repr__`/`__str__`.
- **Enumeration-resistant recovery** — identical "Invalid or expired reset token" messages for every reset failure.
- **Immutable value objects and challenge entities** (MFA challenge, reset token, session) with timezone-aware validation.
- **Refresh-rotation replay policy** is structurally sound (`SessionPolicy.evaluate_refresh_rotation`).

---

## Security findings

### S1 — `User.activate()` can jump `SUSPENDED`/`LOCKED` → `ACTIVE` (state-machine hole) · *Medium* · ✅ FIXED
`domain/identity/account/account.py` — ~~`activate()` is guarded only by `ensure_account_can_be_activated(is_verified)`. A *verified* account in `SUSPENDED` or `LOCKED` can be flipped straight to `ACTIVE`, lifting a suspension/lock without going through `restore()`/`unlock()`~~ — **fixed:** `activate()` now calls `ensure_activation_source_allowed(status, is_verified)`, which only permits `PENDING_VERIFICATION`/`DEACTIVATED*` sources and raises `AccountMustBeRestoredBeforeActivation` / `AccountMustBeUnlockedBeforeActivation` for suspended/locked accounts. Covered by a transition-table test over all eight statuses (`test_activate_transition_table_covers_every_status`).
**Restore path (added):** `POST /identity/users/{id}/restore/` (`RestoreAccountView` → `RestoreAccountUseCase` → `User.restore()`) now brings suspended accounts back — verified accounts to `ACTIVE`, `SUSPENDED_PENDING_VERIFICATION` to `PENDING_VERIFICATION` — so `activate()` can stay strict.

> ~~Follow-up prompt: *"Add an explicit status-transition guard so User.activate() may only transition from DEACTIVATED*/PENDING_VERIFICATION to ACTIVE (suspended/locked must go through restore()/unlock()), and add a transition-table test covering every status pair."*~~

### S2 — Duplicated authentication-eligibility logic with a swallowed reason · *Low* · ✅ FIXED
`domain/identity/authentication/authentication_policy.py` — ~~`evaluate_authentication_eligibility()` wraps `ensure_authentication_allowed()` in `try/except DomainError: allowed=False`, discarding *which* error fired, while the issuer path calls `ensure_authentication_allowed()` directly to get the specific status. Two expressions of the same rule (both must be updated when a status is added).~~ — **fixed:** `ensure_authentication_allowed()` remains the single source of truth for the status rules; `evaluate_authentication_eligibility()` is now the one query that maps each specific error it raises onto a stable `reason` code (`suspended` / `locked` / `inactive`) carried on `AuthenticationEligibility`. The session issuer's `rejection_decision()` translates that reason into the wire-level status — a locked account now surfaces as `LOCKED` (HTTP 423, neutral message "Account is locked. Please try again later.") instead of collapsing into generic `INACTIVE`; suspended/deactivated stay generic 401. The MFA-completion path (`CompleteMfaLoginUseCase`) also re-checks eligibility through the same policy instead of its hand-rolled `is_active` guard. Covered by per-status reason assertions in `test_authentication_policy.py`, login use-case tests, a restricted-account MFA-completion test, and interface tests for locked (423) vs suspended (401) logins.

### S3 — `SecurityReason` is a fail-open word blacklist · *Low* · ✅ FIXED
`domain/identity/shared/security_reason.py` — ~~only forbids substrings `password|token|secret|totp|refresh`. Secret-adjacent words such as `recovery`, `otp`, `2fa`, `backup`, or `grant` pass through into audit logs/events. A blacklist is fragile by design.~~ — **fixed:** the blacklist now also forbids `recovery`, `otp`, `2fa`, `backup`, `grant`, `passphrase`, and `credential` (12 fragments total, still matched case-insensitively anywhere in the reason). An allowlist stays impractical because admin reasons are free text, so the wider blacklist is the fail-closed direction — a false positive only forces a rephrase. The event-outbox payload-key guard reads the same `FORBIDDEN_FRAGMENTS` constant, so the rule keeps a single source of truth. Covered by per-fragment rejection tests (`test_value_objects.py`), a case-insensitivity test, and serializer-boundary tests (`test_serializers.py`).

> ~~Follow-up prompt: *"Make SecurityReason fail closed (an allowlist of known-safe reason tokens, or a wider forbidden set including 'recovery', 'otp', '2fa', 'backup', 'grant') and add tests for each forbidden fragment."*~~

### S4 — `VerificationChallenge.is_expired()` is a query with side effects · *Low* · ✅ FIXED
`domain/identity/verification/verification_challenge.py` — ~~`is_expired()` calls `self.expire(now)`, which mutates `expired_at` and records a domain event. A predicate that mutates state makes read paths emit events and couples "check" with "mutate".~~ — **fixed:** `is_expired()` is now a pure predicate (`expired_at is not None or now >= expires_at`) with no mutation and no event. `ensure_usable()` calls `expire()` explicitly as a separate step, so the `VerificationChallengeExpired` event is recorded exactly once at the transition. Covered by `test_expired_challenge_records_expiry_and_rejects_verification` in `test_verification_policy.py`.

> ~~Follow-up prompt: *"Split VerificationChallenge expiry: make is_expired() pure (no mutation, no event) and have ensure_usable()/verify() call expire() explicitly as a separate step."*~~

### S5 — Recovery-code entropy is only 64 bits · *Low* · ✅ FIXED
`infrastructure/identity/django_mfa_recovery_codes.py` — ~~`secrets.token_hex(4)-secrets.token_hex(4)` = 16 hex chars ≈ 64 bits. Acceptable for online guessing (bounded by 5 challenge attempts and the HMAC pepper), but below the 128-bit bar if the hash store were ever compromised.~~ — **fixed:** `SecureRecoveryCodeGenerator.generate()` now uses `secrets.token_hex(8)` per half = 32 hex chars = 128 bits, with the HMAC-peppered hashing unchanged. Covered by `test_secure_recovery_code_generator_produces_at_least_128_bits_of_entropy` (asserts 16-hex halves and exactly 128 bits of entropy).

> ~~Follow-up prompt: *"Raise recovery-code entropy to 128 bits (e.g. secrets.token_hex(8) per half) while keeping the HMAC-peppered hashing, and add a test asserting minimum entropy."*~~

### S6 — `Email` regex accepts malformed addresses · *Low* · ✅ FIXED
`domain/identity/credentials/email_address.py` — ~~the pattern `^[a-z0-9_.+-]+@[a-z0-9-]+\.[a-z0-9-.]+$` accepts `a@b..com`, `a@b.com.` (trailing dot), and hyphen-leading/trailing domain labels (`a@-b.com`). Not directly exploitable (email verification exists), but weak input validation.~~ — **fixed:** validation now splits on `@` and checks the local part (max 64 chars, no leading/trailing/consecutive dots, RFC-5322 atom chars) and the domain (≥2 labels, per-label max 63 chars, each label alphanumeric with hyphens only inside — rejecting `-b.com`, `b-.com`, `b..com`, trailing dots, and multiple `@`). Total length stays ≤ 254. Covered by malformed-rejection and well-formed-acceptance param tests in `test_value_objects.py`.

> ~~Follow-up prompt: *"Harden Email validation: reject consecutive dots, leading/trailing dots in the local part, and hyphen-only domain labels (or adopt a small RFC-5322 parser), with tests."*~~

### S7 — `PasswordPolicy` has no breach/common-password blocklist · *Low* · ✅ FIXED
`domain/identity/credentials/password_policy.py` — ~~pure complexity rules (length + char classes). NIST 800-63B recommends length-first policies plus a blocklist of common/breached passwords. Password history exists but a banned-words check does not.~~ — **fixed:** `PasswordPolicy.validate()` now (1) checks a compiled `_COMMON_PASSWORDS` frozenset (≈100 curated entries), matched both on the exact lowercase password and on its alphanumeric-only form so mixed-case/leet variants (`Passw0rd!`, `Qwerty1!`) are caught, and (2) rejects passwords containing the account email or its local part (local parts shorter than 3 chars are skipped). The `email` kwarg is wired through `SetupPasswordUseCase`, `ChangePasswordUseCase`, `ResetPasswordCommandHandler`, and the `RegisterSerializer` (the only serializer that knows the email at validation time). Covered by domain, use-case, and serializer tests in `test_value_objects.py`, `test_password_use_cases.py`, and `test_serializers.py`.

> ~~Follow-up prompt: *"Add a compiled common-password blocklist check (e.g. top-10k list) and a 'password must not contain the account email/local part' check to PasswordPolicy.validate(), with tests."*~~

---

## Tangled & mixed functions

### T1 — `User` is a god aggregate (12 mutators, 5 subdomains, deferred imports) · *Medium* · ✅ FIXED
`domain/identity/account/account.py` — ~~imports at runtime from `authentication`, `mfa`, `oauth`, `verification`, and `authorization` inside method bodies (`mark_verified`, `change_role`, `enable_two_factor`, `link_oauth_provider`, …); the deferred imports are a smell of a circular dependency graph and make the aggregate the hub that knows every subdomain~~ — **fixed:**
- **`account_status_policy.py` (new)** — `AccountStatus` enum plus a pure `AccountStatusPolicy` class now owns *every* status rule: legacy-flag derivation, `is_active`/`is_verified`, the `activate()` source guard, and each `next_status_after_*` transition. The aggregate's mutators just delegate, so the copy-pasted branches that let S1 slip are gone.
- **Deferred imports removed** — `account.py` imports all five subdomains at module level (no `from domain.identity.X` remains inside any method body). This was safe because `domain/identity/__init__.py` imports `.account` first, and `account/__init__.py` now binds its leaf symbols (`AccountStatus`, account errors, `UserRole`) *before* the aggregate module, which is the one load-order invariant the subdomains rely on (documented in the package docstring).
- **Policy collaborators injected** — `User.__init__`/`rehydrate` accept optional `verification_policy`, `role_assignment_policy`, and `mfa_policy` (module-level default singletons, `compare=False`/`repr=False` so they don't leak into equality/repr); `mark_verified`, `change_role`, and the 2FA mutators call the injected policies instead of constructing them inline.
- Covered by the new `test_account_status_policy.py` (57 tests over the transition/guard matrix) plus the pre-existing aggregate transition-table tests.

> ~~Follow-up prompt: *"Refactor the User aggregate: extract a dedicated AccountStatusPolicy/transition module, remove the deferred subdomain imports by injecting small policy collaborators or an event factory, and keep the aggregate focused on account state + events."*~~

### T2 — Status-transition branches are copy-pasted across mutators · *Low* · ✅ FIXED
`domain/identity/account/account_status_policy.py` — ~~`restore()`, `unlock()`, and `activate()` each hand-roll `*_PENDING_VERIFICATION → PENDING_VERIFICATION` / `→ ACTIVE` branches with slightly different guards — exactly the code that let S1 slip through~~ — **fixed:** the policy is now driven by one explicit transition table.
- **`_TRANSITIONS`** — a single `{action: {from_status: to_status}}` table (keyed by a new `AccountAction` enum: `VERIFY`/`DEACTIVATE`/`ACTIVATE`/`SUSPEND`/`RESTORE`/`LOCK`/`UNLOCK`) is the only definition of which transitions are legal. `AccountStatusPolicy.transition()` is the *only* route through which a status may change; any `(from_status, action)` pair missing from the table raises the new `AccountTransitionNotAllowed`, so illegal transitions are impossible by construction.
- **All mutators route through it** — `mark_verified`, `deactivate`, `activate`, `suspend`, `restore`, `lock`, and `unlock` in `User` all delegate to table-driven `next_status_after_*` methods (deactivate/suspend/lock now key on the from-status, which already encodes the unverified dimension, instead of a separate `is_verified` flag). `_ACTIVATION_SOURCE_STATUSES` is derived from the `ACTIVATE` table so the guard and the table cannot drift.
- **Fail-closed fix along the way:** `DEACTIVATED_PENDING_VERIFICATION` used to fall through `mark_verified`'s `.get(status, ACTIVE)` default to `ACTIVE` — verification silently lifting a deactivation, the same class as S1. The table now maps it to `DEACTIVATED` (verification flips only the verified dimension; each unverified status gets its verified counterpart).
- **Only the verification-dimension guards stay outside the table** — `ensure_can_activate()` (activation sources must be verified, never suspended/locked) and the restore/unlock lift for unverified restricted accounts — because they gate on `is_verified`, not on the status mapping.
- Covered by the rewritten `test_account_status_policy.py` (103 tests): exact per-action source-set completeness, every undefined pair raising, illegal cross-action spot checks, string coercion, and table/`next_status_after_*` agreement.

> ~~Follow-up prompt: *"Extract a single status-transition table (dict of {from_status: {action: to_status}}) and make activate/restore/unlock/suspend/lock/deactivate/mark_verified all route through it, so illegal transitions are impossible by construction."*~~

### T3 — `User.change_password()` smuggles policy dependencies through kwargs · *Low* · ✅ FIXED
`domain/identity/account/account.py` — ~~`change_password(new_password_hash, ..., plain_password=None, password_history=None, password_verifier=None)` mixes history checking into password rotation via three optional kwargs; the "must all be present together" invariant is only enforced with a manual `ValueError`~~ — **fixed:**
- **`PasswordChangePolicy` (new, `domain/identity/credentials/password_change_policy.py`)** — a frozen dataclass bundling `history` + `candidate` + `verifier`, with the reuse check moved into its `ensure_not_reused()`. Because all three fields are required at construction, the all-or-nothing invariant is now structural — a partially-specified reuse check cannot be expressed, so the aggregate's manual `ValueError` is gone.
- **`User.change_password()`** now takes a single `policy: PasswordChangePolicy | None` collaborator; `None` means no reuse check (the plain rotate-and-record path used by tests/registration). `now` stays the standard mutator clock param, consistent with every other `User` mutator.
- **Call sites** — `ChangePasswordUseCase`, `SetupPasswordUseCase`, and `ResetPasswordCommandHandler` build the policy from the repository's history + the hasher's `verify`.
- Covered by `test_password_change_policy.py` (reuse rejection, new-password acceptance, every-entry checking, unrepresentable partial policy) plus aggregate integration tests in `test_entities.py` (rejection leaves hash/version/events untouched; acceptance rotates and records `UserPasswordChanged`).

> ~~Follow-up prompt: *"Introduce a PasswordChangePolicy object (history, verifier, now) passed as one collaborator to User.change_password() instead of three optional kwargs, and move the reuse check into the policy."*~~

### T4 — `MfaPolicy` has three responsibilities · *Low* · ✅ FIXED
`domain/identity/mfa/mfa_policy.py` — ~~challenge verification, recovery-code consumption, and method enable/disable checks all live in one class~~ — **fixed:** the class is split into three focused policies, with `MfaPolicy` kept as a thin backward-compatible facade so the public exports stay stable:
- **`MfaChallengePolicy`** — the challenge lifecycle (TTL/attempt limits, `issue_challenge`, `verify_challenge`, `verify_totp`, remaining-TTL).
- **`RecoveryCodePolicy`** — `consume_recovery_code` (single-use consumption).
- **`MfaMethodPolicy`** — `can_enable_method`/`can_disable_method`.
- **`MfaPolicy` facade** — retains the pre-T4 API (fields `challenge_ttl`/`max_attempts`, classmethods, every method) and delegates each responsibility to the focused policy that owns it; `MfaVerificationResult`/`RecoveryCodeConsumptionResult` unchanged.
- **Consumers migrated to the focused policies** — the aggregate's injected 2FA collaborator is now `MfaMethodPolicy`; `BeginMfaEnrollmentUseCase`, `ConfirmMfaEnrollmentUseCase`, `AuthenticatedSessionIssuer`, and `CompleteMfaLoginUseCase` use `MfaChallengePolicy`; `ConsumeRecoveryCodeUseCase` (kwarg renamed to `recovery_code_policy`) uses `RecoveryCodePolicy`; `DjangoMfaChallengeStore` uses `MfaChallengePolicy`. `GoogleLoginUseCase`'s passthrough and `services.py` (which only ever used the defaults) are unaffected.
- Covered by the pre-existing `test_mfa_policy.py` (which now doubles as the facade-compat suite) plus the new `test_mfa_policy_split.py` (focused-policy behavior + facade-delegation equivalence).

> ~~Follow-up prompt: *"Split MfaPolicy into MfaChallengePolicy, RecoveryCodePolicy, and MfaMethodPolicy, keeping the public __init__ exports stable."*~~

### T5 — Deprecated secret accessors are still load-bearing · *Low* · ✅ FIXED
~~`SecretValue.reveal()/raw_value`, `TOTPSecret.reveal()/raw_value`, `PasswordHash.reveal()/raw_value` are marked "deprecated" yet are the **only** accessors used by infrastructure that must encrypt/decrypt real values (`django_oauth_token_repository.py`, `django_pending_oauth_link_store.py`). Two names for one value invite a logging mistake.~~ — **fixed:** the deprecated generic aliases are **removed entirely** (not just un-deprecated) from `SecretValue`, `TOTPSecret`, and `PasswordHash`; each secret type now exposes exactly **one purpose-named accessor** — `reveal_for_password_verification()`, `reveal_for_totp_verification()`, and `reveal_for_provider_sync()` (the OAuth token values, which inherit the base behavior via `SecretValue`, never had their own aliases). The two encrypting infra call sites (`django_oauth_token_repository.py`, `django_pending_oauth_link_store.py`) now read via `reveal_for_provider_sync()`. Grep-verified: zero remaining `.reveal(`/`.raw_value(` callers on secret types. Covered by a new `TestSinglePurposeSecretAccessors` guard suite in `test_value_objects.py` asserting each type has its purpose-named accessor and *no* `raw_value`/`reveal` attribute (base class included), plus updated `raw_value → reveal_for_provider_sync` assertions in the OAuth repo/store tests.

> ~~Follow-up prompt: *"Remove the truly-dead reveal() aliases and keep exactly one purpose-named accessor per secret type (e.g. reveal_for_totp_verification / raw_value for encryption); update the infra call sites and grep for stray usage."*~~

### T6 — `OAuthToken.link_to()` has a dead parameter · *Trivial* · ✅ FIXED
`domain/identity/oauth/oauth_token.py` — ~~`occurred_at` is validated but never stored, and relinking records no event~~ — **fixed:**
- **`OAuthToken.linked_at`** — the entity gains a `linked_at: datetime | None` field (timezone-validated in `__post_init__`); `link_to()` now stores the relink moment there (`_now_or_system(occurred_at)`), so the previously-dead parameter is load-bearing. A no-op relink (`account_id == self.user_id`) leaves it untouched.
- **Persisted end-to-end** — `linked_at` is added to the Django `OAuthToken` model (`0016_oauth_token_linked_at`, nullable for legacy rows) and round-tripped through `DjangoOAuthTokenRepository.save`/`_to_domain`; `makemigrations --check` reports no drift.
- **Events** — no new `UserOAuthRelinked` event type was needed: relinking already records `UserOAuthLinked` on the *account* aggregate (`ConfirmOAuthRelinkUseCase` → `target_account.relink_oauth_provider()`), which is the aggregate that owns event emission in this design; the token entity stays a plain entity.
- Covered by entity tests (relink sets `linked_at`; same-account no-op preserves it; naive relink time rejected; naive constructor `linked_at` rejected) plus a use-case assertion that the persisted token carries the relink timestamp.

> ~~Follow-up prompt: *"Use occurred_at to set a linked_at timestamp on OAuthToken.link_to() (and record a UserOAuthRelinked event) or drop the parameter."*~~

### T7 — Minor verification tangles · *Low* · ✅ FIXED
`domain/identity/verification/` + `domain/identity/account/account.py` — ~~`mark_verified()` doesn't rotate `auth_token_version` while the other mutators do (undocumented), and `VerificationChallenge.verify()` records no event on a failed attempt~~ — **fixed:**
- **`auth_token_version` policy documented and pinned** — `User.mark_verified()` now carries a docstring explaining the deliberate non-rotation: an unverified account can never hold live tokens (authentication requires `ACTIVE` + verified status via `ensure_authentication_allowed`), so there is nothing to invalidate at verification time; the version stays a reliable revocation clock for credentials/status changes that *can* affect live sessions. A pinning test (`test_mark_verified_does_not_rotate_auth_token_version`) prevents silent drift if that invariant ever changes.
- **`VerificationAttemptFailed` event (new)** — `VerificationChallenge.verify()` records `VerificationAttemptFailed` (user_id, challenge_id, purpose, running `failed_attempts` count) on every wrong-code attempt, closing the domain-level failed-attempt observability gap; the challenge's own `failed_attempts` counter still enforces the attempt limit. Exported from `domain/identity/verification` and `domain/identity`.
- **Reach note:** the code-entry `verify()` path is today a domain capability — email verification authenticates via the signed token + `consume()`, and MFA uses the separate `MfaChallengePolicy` — so the event surfaces through `pull_events()` whenever a code-entry flow calls `verify()` (it is exercised by the domain tests; no production path dispatches it yet).
- Covered by new tests: failed attempt records the event with the correct count, repeated failures record a running count, no success event leaks on failure, and the new event is included in the secret-field guard suite.

Remaining (unchanged, style-only): `VerificationPolicy` also hosts `ensure_terminal_challenge_succeeded`, and `VerificationChallenge`/`OAuthToken` are mutable dataclasses while most entities are frozen — acknowledged, not worth a churny refactor.

> ~~Follow-up prompt: *"Tidy verification internals: document (or unify) the auth_token_version policy on mark_verified, and emit a VerificationAttemptFailed event on failed code attempts."*~~

---

## Follow-up prompts (copy-paste list)

All findings are closed (S1–S7, T1–T7 — see "Previously closed findings" below). No open follow-up prompts remain.

---

## Previously closed findings (context)

Already fixed in earlier passes and verified by tests:

- Verification internals (T7): `mark_verified`'s deliberate `auth_token_version` non-rotation is documented + pinned by test, and `VerificationChallenge.verify()` emits a new `VerificationAttemptFailed` event (with running failure count) on wrong-code attempts.
- `OAuthToken.link_to()` dead parameter (T6): the entity gains a `linked_at` timestamp set from `occurred_at`, persisted through the Django model (`0016_oauth_token_linked_at`) and repository round-trip; relinking already emits `UserOAuthLinked` via the account aggregate.
- Single-purpose secret accessors (T5): deprecated `reveal()`/`raw_value` aliases removed from `SecretValue`/`TOTPSecret`/`PasswordHash`; each secret type exposes exactly one purpose-named accessor (`reveal_for_password_verification` / `reveal_for_totp_verification` / `reveal_for_provider_sync`), infra call sites updated, guard tests added.
- MFA policy split (T4): `MfaChallengePolicy` / `RecoveryCodePolicy` / `MfaMethodPolicy` with `MfaPolicy` as a delegating facade; all consumers migrated to the focused policies.
- Password-change policy (T3): `PasswordChangePolicy` bundles history+candidate+verifier into one collaborator for `User.change_password()` (the all-or-nothing invariant is structural), with the reuse check moved out of the aggregate and all three call sites updated.
- Status-transition table (T2): `_TRANSITIONS` in `account_status_policy.py` (keyed by the new `AccountAction` enum) is the only definition of legal transitions; `transition()` is the single route and raises `AccountTransitionNotAllowed` for anything undefined, with `_ACTIVATION_SOURCE_STATUSES` derived from the table. The aggregate's mutators all delegate to it; verification no longer lifts a deactivation (`DEACTIVATED_PENDING_VERIFICATION → DEACTIVATED`).
- `User` aggregate refactor (T1): all status rules live in `AccountStatusPolicy` (`account_status_policy.py`), the deferred method-body subdomain imports are gone (hoisted to module level behind the leaf-first `account/__init__.py` load order), and `VerificationPolicy`/`RoleAssignmentPolicy`/`MfaPolicy` are injected collaborators with module-level defaults.
- `PasswordPolicy` common-password + email-similarity checks (S7): compiled ~100-entry blocklist (exact + alphanumeric-normalized match) and an email/local-part containment check wired through setup/change/reset/register flows.
- `Email` validation (S6): local part rejects leading/trailing/consecutive dots and multiple `@`; domain requires ≥2 labels, each alphanumeric with hyphens only inside, so `a@b..com`, `a@b.com.`, and `a@-b.com` are all rejected.
- Recovery-code entropy (S5): `SecureRecoveryCodeGenerator` now mints 32 hex chars (128 bits) via `secrets.token_hex(8)` per half; entropy test pins the format.
- `SecurityReason` fail-closed blacklist (S3): the forbidden-fragment set now includes `recovery`, `otp`, `2fa`, `backup`, `grant`, `passphrase`, and `credential`, with the event-outbox payload-key guard sharing the same constant.
- `VerificationChallenge.is_expired()` side-effect query (S4): the predicate is now pure; `ensure_usable()` calls `expire()` explicitly so the expiry event is recorded once at the transition.
- `User.activate()` state-machine hole (S1): explicit source-status guard added with a transition-table test.
- OAuth provider-email trust fails closed on missing claims (`is_provider_email_verification_trusted`).
- Verification-code digests are keyed HMAC-SHA256 with a required pepper (no unsalted path).
- Admin suspension/lockout of unverified accounts: `status` column on the Django `User` model (`0015_user_status`) preserves `*_PENDING_VERIFICATION` variants through repository round-trips; governance admin surfaces it.
- Authentication eligibility (S2): `ensure_authentication_allowed()` is the single rule; `evaluate_authentication_eligibility()` returns a specific `reason` (`suspended`/`locked`/`inactive`); the issuer and the MFA-completion path both route through it, with locked accounts surfacing as `LOCKED` (423, neutral message) instead of generic `INACTIVE`.
- Recovery-code MFA logins no longer grant the `step_up` claim (`CompleteMfaLoginUseCase` issues `step_up=not recovery_accepted`).
