# Identity Model

**Scope:** the domain definition of an identity in LinkaPro. This is the
foundation the JWT/authentication layers build on — no token format, no Django
`User` mapping, no HTTP contract is defined here. Everything in this document
is modeled in `domain/identity/**`.

**Status:** step 1 of the identity work. Pre-existing subdomains (account,
authentication, authorization, credentials, mfa, oauth, recovery, sessions,
verification) already covered most of the model; this step added the explicit
`Identity` entity, `Authenticator`, resource-scoped permissions, `SecurityEvent`,
and username support, and made "the email is not the identity key" a structural
invariant.

---

## 1. What is an identity?

An identity is **the durable record of who a principal is**, independent of
any single way of proving or contacting them.

Three things are deliberately kept separate:

1. **The principal key** — an immutable UUID (`User.id`). This never changes
   for the life of the account. It is the only stable key used by sessions,
   tokens, audit records, and cross-domain references.
2. **The identifiers** — the mutable ways the principal is known: the email
   address and an optional username. These live on the `Identity` entity and
   **can change**. The email in particular is *not* an identity key: changing
   it must not change who the principal is, only how they are reached.
3. **The authentication factors** — how the principal proves they are who
   they claim to be (password, TOTP app, recovery codes, OAuth provider).
   These are `Authenticator` records backed by credential value objects.

> **Invariant 1 — the email is not the identity key.** `User.id` is. Changing
> the email is a supported, modeled operation (`User.change_email()`), and it
> only affects the identifier and the verification dimension — never the key.

---

## 2. The model chain

```
User → Identity → Credential → Authenticator → Role → Permission → Resource → Session
```

| Concept | Model | Lives in | Notes |
|---|---|---|---|
| **User** | `User` (aggregate) | `domain/identity/account/account.py` | The principal + account lifecycle. Owns the `Identity`. |
| **Identity** | `Identity` (entity, owned) | `domain/identity/identity/identity.py` | Mutable identifiers (email, optional username) + email-verification flag. New in this step. |
| **Credential** | `PasswordHash`, `TOTPSecret`, `RecoveryCode`, OAuth tokens | `domain/identity/credentials/`, `mfa/`, `oauth/` | The secret material. Never the key. |
| **Authenticator** | `Authenticator` (entity) + `AuthenticatorPolicy` | `domain/identity/authenticator/` | Registered methods/factors (password, totp, recovery_code, oauth). New in this step. |
| **Role** | `UserRole` | `domain/identity/account/account_role.py` | PLANNER / VENDOR / ADMIN. |
| **Permission** | `Permission` | `domain/identity/authorization/permission.py` | The capability verbs. |
| **Resource** | `Resource` / `ResourcePermission` | `domain/identity/authorization/resource.py` | What permissions target (type + optional instance). New in this step. |
| **Session** | `IdentitySession`, `SessionId`, `TokenFamily` | `domain/identity/sessions/` | A device/session with refresh-token family. |

`User` owns the `Identity` (composition, one per account); everything else is
referenced by `user_id` — a standalone entity or a value object, consistent
with how `IdentitySession` already works.

---

## 3. Aspect-by-aspect definition

### 3.1 User ID — immutable UUID
`User.id: uuid.UUID`. Set at registration, never mutated, protected from
direct writes like every sensitive field. It is the `user_id` used by
sessions, OAuth links, challenges, security events, and the event outbox.

### 3.2 Email identity
`Identity.email: Email` (value object, `credentials/email_address.py`).

- Normalized (lowercase, trimmed) and validated at construction.
- **Mutable** via `User.change_email()` — see §4.
- Read through the `User.email` property; direct writes raise
  `AttributeError` ("must be changed through the change_email() mutator").
- Password policy already rejects passwords containing the account email
  (`PasswordPolicy.validate(..., email=...)`).

### 3.3 Username (optional)
`Identity.username: Username | None` (value object, `identity/username.py`).

- Optional: the system authenticates by email, not username. Support is
  modeled so it can be enabled (a login-by-username path is a later step).
- Format: 3–30 chars, lowercase alphanumeric runs joined by a single
  `.`/`_`/`-`; no leading/trailing/consecutive separators. Normalized to
  lowercase.
- Mutable via `User.set_username()` / `Identity.set_username()`. Uniqueness
  is a persistence concern, not a value-object rule.
- Username is **not an authentication factor**, so changing it does not
  rotate `auth_token_version` (contrast with email, §4).

### 3.4 Account status
`User.status: AccountStatus` (`account/account_status_policy.py`) — the
lifecycle state machine: `PENDING_VERIFICATION`, `ACTIVE`, `DEACTIVATED*`,
`SUSPENDED*`, `LOCKED*` (each restriction has a `*_PENDING_VERIFICATION`
variant for accounts restricted before they verified). Every transition routes
through the single `_TRANSITIONS` table; undefined pairs are impossible by
construction. `is_active` derives from status.

### 3.5 Email verification status
Two views of one fact, kept in sync by the mutators:

- `AccountStatusPolicy.is_verified(status)` — the verified dimension of the
  lifecycle (ACTIVE/DEACTIVATED/SUSPENDED/LOCKED are verified; the
  `*_PENDING_VERIFICATION` variants are not).
- `Identity.email_verified` — the flag on the identity record.

Synchronization points: construction/rehydration, `mark_verified()`
(both become verified), and `change_email()` (both become unverified — the
new address must be re-verified).

### 3.6 MFA status
- Account-level: `User.two_factor_enabled` (TOTP), toggled by
  `enable_two_factor()` / `disable_two_factor()` under `MfaMethodPolicy`.
  Both rotate `auth_token_version` (sessions are invalidated).
- Method-level: `Authenticator` records (`AuthenticatorType.TOTP`,
  `RECOVERY_CODE`) with enable/disable state.
- Challenges: `MfaChallengePolicy` (`mfa/mfa_policy.py`) — TTL, attempt
  limits, TOTP verification, recovery-code consumption.

### 3.7 Authentication methods
The `Authenticator` registry + `AuthenticatorPolicy`:

- `PASSWORD` — backed by `PasswordHash` (one per user).
- `TOTP` — backed by `TOTPSecret` (one per user).
- `RECOVERY_CODE` — backed by `RecoveryCode` set.
- `OAUTH` — backed by `OAuthToken` (multiple providers allowed).

`AuthenticatorPolicy` enforces singleton rules (one password, one TOTP) and
is a pure `ensure_can_register` / `can_register` pair.

### 3.8 Roles
`UserRole` (PLANNER / VENDOR / ADMIN). Public registration allows
PLANNER/VENDOR only; ADMIN cannot self-register. Role changes require an
authorizing actor (`RoleAssignmentPolicy`) and rotate `auth_token_version`.

### 3.9 Permissions
- `Permission` — the capability verbs (`identity.assign_user_role`,
  `identity.assign_admin_role`, `identity.administer_account`).
- `ROLE_PERMISSIONS` — role → granted `Permission` set.
- **Resource scoping (new)** — `Resource(type, resource_id?)` names what a
  permission applies to; `ResourcePermission` pairs them; `permission_covers()`
  answers "does this grant reach this resource?" with three reachability
  levels (global grant → type-wide grant → instance grant). Roles can
  therefore grant scoped permissions (e.g. administer *this* user) instead of
  only global ones.

### 3.10 Sessions / devices
`IdentitySession` (id, user_id, token family, status, revoked metadata) plus
`TokenFamily` rotation/replay protection (`SessionPolicy`). Device context
(`device_label`) is tracked at the interface/infrastructure layer
(`IdentitySession` Django model). "Sign out everywhere" revokes all families
and rotates the user's `auth_token_version`.

### 3.11 Recovery mechanisms
- `RecoveryCode` — HMAC-peppered, single-use, 128-bit entropy; consumed via
  `RecoveryCodePolicy`.
- `PasswordReset` / `PasswordResetToken` — enumeration-resistant, expiring,
  single-use; `PasswordResetPolicy` gates issuance and completion.

### 3.12 Security events
`SecurityEvent` (`security/security_event.py`) — an immutable, append-only
record: `user_id`, `event_type` (`SecurityEventType`), `severity` (derived
default per type, overridable), `occurred_at`, `ip_address`, `user_agent`,
`device_label`, and read-only `details`. Written by application services as
aggregate events fire; never mutated after creation. The domain events
(`UserLoggedIn`, `UserEmailChanged`, `UserSuspended`, …) are the triggers;
the `SecurityEvent` record is the durable audit row.

### 3.13 Account lifecycle
`AccountStatusPolicy` transition table: VERIFY / DEACTIVATE / ACTIVATE /
SUSPEND / RESTORE / LOCK / UNLOCK / **CHANGE_EMAIL** (new). Every mutator on
`User` (and `Identity`) routes through it or the injected subdomain policies,
records a domain event, and rotates `auth_token_version` where sessions must
be invalidated. The one deliberate exception — `mark_verified()` does not
rotate — is documented in the code and pinned by a test.

---

## 4. Changing the email (the "email can change" flow)

`User.change_email(new_email)`:

1. No-op when the address is unchanged.
2. Updates `Identity.email` and stamps `email_changed_at`.
3. Drops the verified dimension via the `CHANGE_EMAIL` transition
   (ACTIVE → PENDING_VERIFICATION; DEACTIVATED/SUSPENDED/LOCKED → their
   `*_PENDING_VERIFICATION` variants; already-unverified statuses keep their
   state).
4. Rotates `auth_token_version` — every live session is invalidated
   immediately (this is a credential-adjacent change, unlike a plain
   verification).
5. Records `UserEmailChanged(previous_email, new_email, auth_token_version)`.

The account cannot authenticate until the new address is verified
(`ensure_authentication_allowed` requires ACTIVE + verified), which closes
the takeover window: the old address is released, the new one is not usable
until proved.

---

## 5. What was added in this step

| Addition | Location |
|---|---|
| `Identity` entity (owned by `User`) | `domain/identity/identity/identity.py` |
| `Username` value object | `domain/identity/identity/username.py` |
| `Authenticator` + `AuthenticatorType` + `AuthenticatorPolicy` | `domain/identity/authenticator/` |
| `SecurityEvent` + `SecurityEventType` + `SecurityEventSeverity` | `domain/identity/security/security_event.py` |
| `Resource` / `ResourcePermission` / `permission_covers` | `domain/identity/authorization/resource.py` |
| `AccountAction.CHANGE_EMAIL` transition | `domain/identity/account/account_status_policy.py` |
| `User.change_email()`, `User.set_username()`, email/username properties | `domain/identity/account/account.py` |
| `UserEmailChanged`, `UserUsernameChanged` events | `domain/identity/account/account_events.py` |
| `User.rehydrate(..., username=...)` (persistence can opt in) | `domain/identity/account/account.py` |
| Definition + tests | `docs/identity_model.md`, `tests/domain/identity/test_identity_model.py` |

Unchanged by design: the `User` aggregate's constructor/rehydration still
accept `email` (now routed into the `Identity`), so application and
infrastructure call sites keep working; the Django `User` model is untouched
(username persistence is a later step).

## 6. Next steps (not this step)

- Wire `SecurityEvent` writing into the application services that already
  emit the corresponding domain events.
- Persist username (Django model + repository round-trip) and decide the
  login-by-username path.
- JWT issuance/validation on top of `auth_token_version`, roles, and
  permissions (resource-scoped claims).
- Optional: rename the aggregate `User` → `Account` as one explicit
  migration once package boundaries are stable (see
  `docs/identity_aggregate_naming.md`).
