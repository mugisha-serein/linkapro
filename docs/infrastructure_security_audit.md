# Infrastructure Layer — Security & Architecture Audit

**Date:** 2026-08-22  
**Scope:** `linkapro/infrastructure/` — adapters, identity, repos, security, events

---

## Table of Contents

1. [Critical Vulnerabilities](#1-critical-vulnerabilities)
2. [High Weaknesses](#2-high-weaknesses)
3. [Bypassable Security Controls](#3-bypassable-security-controls)
4. [Mixed Functionality / God Files](#4-mixed-functionality--god-files)
5. [Weaknesses & Code Smells](#5-weaknesses--code-smells)
6. [Fix Summary Table](#6-fix-summary-table)

---

## 1. Critical Vulnerabilities

### V-01: Identity Event Outbox Uses `vars()` — Leaks Internal State

**File:** `infrastructure/identity/django_identity_event_outbox.py`  
**Line:** `_event_payload()`

```python
payload = asdict(event) if is_dataclass(event) else dict(vars(event))
```

**Risk:** `vars()` exposes ALL instance attributes including private fields, database connections, or non-serializable objects. Combined with `default=str`, this can leak sensitive internal state into the outbox payload (stored in plaintext in the DB). The `auth_token_version` is explicitly popped but other sensitive fields are not filtered.

**Fix:** Use explicit `to_dict()` protocol or a whitelist of allowed fields, matching the pattern in `infrastructure/events/outbox.py`.

---

### V-02: JWT Token Service Uses `HS256` for Password Reset / Email Verification Tokens

**File:** `infrastructure/identity/jwt_token_service.py`

```python
return jwt.encode(payload, settings.SECRET_KEY, algorithm="HS256")
```

**Risk:** `HS256` (symmetric) means the same `SECRET_KEY` signs ALL token types (password reset, email verify, temp MFA tokens). If `SECRET_KEY` is compromised, an attacker can forge any token type. Additionally, `SECRET_KEY` is the Django signing key — using it for JWTs conflates two distinct security domains.

**Fix:** Use asymmetric keys (RS256/ES256) for tokens that may be verified by third parties, or at minimum use a dedicated signing key separate from `DJANGO_SECRET_KEY`.

---

### V-03: MFA Recovery Codes Stored in Redis Without Persistence

**File:** `infrastructure/identity/django_mfa_recovery_codes.py`

```python
cache.set(
    _recovery_codes_key(user_id),
    _serialize_recovery_codes(recovery_codes),
    timeout=None,
)
```

**Risk:** Recovery codes are stored in Redis with `timeout=None`. If Redis restarts/crashes, ALL users lose their recovery codes. This is a data-loss vulnerability that can lock users out permanently if they lose their TOTP device.

**Fix:** Store recovery codes in the database (append-only table) with a Redis cache layer, not Redis-only. Alternatively, store encrypted recovery codes in the DB and cache the hashes.

---

### V-04: `hmac.new` Used Instead of `hmac.HMAC` — Deprecated API

**File:** `infrastructure/security/service_auth.py`

```python
return hmac.new(
    key.encode("utf-8"), canonical.encode("utf-8"), hashlib.sha256
).hexdigest()
```

Also in `infrastructure/identity/jwt_token_service.py` and `infrastructure/identity/django_mfa_recovery_codes.py`.

**Risk:** `hmac.new` is a deprecated alias for `hmac.HMAC`. While it works, it may be removed in future Python versions and signals lack of attention to security-critical code.

**Fix:** Replace all `hmac.new(...)` with `hmac.HMAC(...)`.

---

## 2. High Weaknesses

### W-01: JWT Authentication Makes 5 Sequential Redis/DB Calls Per Request

**File:** `infrastructure/identity/hardened_jwt_authentication.py`

```python
blacklist.is_blacklisted(jti)  # Redis GET
blacklist.is_family_blacklisted(family)  # Redis GET
is_token_revoked_for_user(...)  # Redis GET
token_version_matches_user(...)  # DB SELECT
identity_session_is_active(...)  # DB SELECT/EXISTS
```

**Risk:** Each authenticated request makes 5 separate calls (2 Redis + 3 DB). Under load this creates significant latency and DB pressure. A single slow DB query blocks the entire auth chain.

**Fix:** Batch the Redis checks into a single `MGET` or pipeline. Cache the DB lookups (session state, token version) in Redis with short TTL. Consider a Lua script for atomic Redis checks.

---

### W-02: Session Revocation Uses Django Cache (Redis) — TTL-Bounded

**File:** `infrastructure/identity/django_session_revocation.py`

```python
cache.set(_session_revocation_key(user_id), revoked_at, timeout=ttl)
```

**Risk:** Session revocation records live in Redis with a TTL equal to the refresh token lifetime. After the TTL expires, the revocation record is gone. If a refresh token is revoked and then the user refreshes after the TTL expires, the revoked session could become active again.

**Fix:** Store revocation timestamps in the database (durable) with Redis as a fast-lookup cache. The DB is the source of truth; Redis is the performance layer.

---

### W-03: VaultKeyProvider Stores Token in Memory Without Encryption

**File:** `infrastructure/identity/encryption/vault_key_provider.py`

```python
self._token: str | None = None
self._token_expires_at: float = 0.0
```

**Risk:** The Vault token is stored in plaintext in process memory. If the process memory is dumped (e.g., via `/proc/<pid>/mem` or a crash dump), the token is exposed. The token grants access to encrypt/decrypt all PII.

**Fix:** While full memory encryption is impractical, ensure the token is cleared immediately on auth failure (`_clear_token`), and consider using short-lived tokens with frequent renewal. At minimum, document this as a known risk.

---

### W-04: `DjangoIdentityUnitOfWork` Uses `transaction.set_rollback(True)` — Global Side Effect

**File:** `infrastructure/identity/django_unit_of_work.py`

```python
def rollback(self) -> None:
    self._committed = False
    transaction.set_rollback(True)
```

**Risk:** `transaction.set_rollback(True)` is a **global** setting that affects ALL database connections in the current thread. If called in a nested context, it can cause unrelated operations to roll back.

**Fix:** Use `transaction.atomic()` savepoints instead of the global rollback flag. The events layer's `EventUnitOfWorkImpl` already does this correctly.

---

### W-05: Password Reset Token HMAC Key Loaded from Settings on Every Call

**File:** `infrastructure/identity/jwt_token_service.py`

```python
def password_reset_value_hash(value: str) -> str:
    hash_key = str(getattr(settings, "PASSWORD_RESET_HASH_KEY", "") or "").strip()
```

**Risk:** The hash key is read from `settings` on every invocation. If the setting is missing at runtime (e.g., misconfigured env), it raises `ImproperlyConfigured` inside a hash function — an unexpected place for a config error.

**Fix:** Cache the key at module load time with a clear error message, similar to how `MFA_RECOVERY_CODE_HASH_KEY` is handled.

---

## 3. Bypassable Security Controls

### B-01: `HardenedJWTAuthentication` Bypasses `identity_session_is_active` for Sessionless Tokens

**File:** `infrastructure/identity/hardened_jwt_authentication.py`

```python
if not identity_session_is_active(session_id, family):
    raise InvalidToken("Identity session has been revoked")
```

If `session_id` is `None` (no session claim), `identity_session_is_active` returns `True`:

```python
def identity_session_is_active(session_id, token_family=None):
    if not session_id:
        return True  # <-- bypass
```

**Risk:** Tokens without a session ID claim skip session revocation entirely. An attacker who can forge or obtain a token without a session claim bypasses all session-level revocation.

**Fix:** Either require `session_id` in all access tokens, or treat missing `session_id` as a revocation failure (deny by default).

---

### B-02: `is_token_revoked_for_user` Returns `False` When Redis Key Expires

**File:** `infrastructure/identity/django_session_revocation.py`

```python
def is_token_revoked_for_user(user_id, issued_at):
    revoked_after = cache.get(_session_revocation_key(user_id))
    if revoked_after is None:
        return False  # <-- key expired or never set
```

**Risk:** After the Redis TTL expires, `revoked_after` is `None`, and the function returns `False` — meaning the token is NOT revoked. Combined with W-02, this creates a window where revoked tokens become valid again.

**Fix:** Check the database for the user's `auth_token_version` as a fallback when the cache key is missing.

---

### B-03: Google OAuth Adapter JWKS Cache Is Class-Level — Shared Across Workers

**File:** `infrastructure/identity/google_oauth_adapter.py`

```python
_jwks_cache: ClassVar[dict] = {"fetched_at": 0.0, "keys": None}
```

**Risk:** In a multi-worker deployment (gunicorn, uvicorn workers), each worker has its own copy of this class variable. The cache is per-process, not per-deployment. If Google rotates keys, stale keys in one worker could accept tokens signed with old keys (while other workers reject them).

**Fix:** Use a shared cache (Redis) for JWKS keys, or accept the per-process cache but ensure the TTL is short (already 300s — acceptable but should be documented).

---

### B-04: `password_reset_value_hash` and `service_mac` Use SHA-256 — Acceptable but Not Optimal

**Files:** `infrastructure/security/service_auth.py`, `infrastructure/identity/jwt_token_service.py`, `infrastructure/identity/django_mfa_recovery_codes.py`

**Risk:** SHA-256 is adequate for HMAC but not for password hashing (which uses Django's PBKDF2 separately). For service auth MACs and recovery code hashes, SHA-256 is acceptable. No immediate fix needed, but note that recovery codes use HMAC-SHA256 with a static pepper — if the pepper leaks, all codes can be brute-forced offline.

**Fix:** Consider using Argon2 or bcrypt for recovery code hashing if the pepper is compromised. For HMAC-SHA256, ensure the pepper is stored in a secrets manager, not env vars.

---

## 4. Mixed Functionality / God Files

### G-01: `jwt_token_service.py` — God File (350+ lines, 15+ methods)

**File:** `infrastructure/identity/jwt_token_service.py`

**Mixes:**
- Access/Refresh token creation (SimpleJWT)
- Password reset token lifecycle (PyJWT)
- Email verification token lifecycle (PyJWT)
- Temp MFA token lifecycle (PyJWT)
- Token inspection/decoding
- Step-up token issuance
- Token rotation logic
- HMAC hashing utilities
- Environment validation

**Risk:** Single point of failure. Changes to password reset logic could accidentally break MFA tokens. Testing requires mocking 4+ different token types.

**Fix:** Split into focused classes:
- `AccessTokenService` — access/refresh token creation and rotation
- `PasswordResetTokenService` — reset token lifecycle
- `EmailVerificationTokenService` — email verification lifecycle
- `MfaTokenService` — temp tokens and step-up tokens
- `TokenHashingService` — HMAC utilities

---

### G-02: `google_oauth_adapter.py` — God File (280+ lines)

**File:** `infrastructure/identity/google_oauth_adapter.py`

**Mixes:**
- OAuth URL building
- Token exchange (HTTP client)
- JWKS fetching and caching
- ID token validation (JWT verification)
- User info fetching
- Domain command building
- Name parsing utilities
- HTTPS enforcement

**Fix:** Split into:
- `GoogleOAuthClient` — HTTP interactions (token exchange, userinfo, JWKS)
- `GoogleIdTokenValidator` — JWT verification logic
- `GoogleOAuthAdapterFactory` — URL building and command construction

---

### G-03: `django_user_repository.py` — God File (220+ lines)

**File:** `infrastructure/identity/django_user_repository.py`

**Mixes:**
- User CRUD (get_by_id, get_by_email, save, delete, deactivate)
- Password history management
- TOTP secret encryption/decryption
- Domain model mapping
- Status derivation logic

**Fix:** Split into:
- `DjangoUserRepository` — pure CRUD + mapping
- `DjangoPasswordHistoryRepository` — password history management
- `DjangoTotpSecretRepository` — TOTP secret encryption/decryption

---

### G-04: `marketplace_projection.py` — God File (180+ lines)

**File:** `infrastructure/adapters/marketplace_projection.py`

**Mixes:**
- Vendor sync to marketplace (POST)
- Vendor delete from marketplace (DELETE)
- Marketplace listing query (GET)
- Payload building
- Signed request construction
- Configuration validation
- Vendor eligibility checks

**Fix:** Split into:
- `MarketplaceProjectionClient` — HTTP interactions
- `VendorPayloadBuilder` — payload construction
- `MarketplaceConfig` — configuration validation

---

## 5. Weaknesses & Code Smells

### S-01: `DjangoSecurityEventRepository` — No Index Hint, Unbounded Query

**File:** `infrastructure/identity/django_security_event_repository.py`

```python
def list_for_user(self, user_id, *, limit=50):
    rows = SecurityEventRecord.objects.filter(user_id=user_id).order_by("-occurred_at")[
        :limit
    ]
```

**Fix:** Add `db_index=True` on `user_id` and `occurred_at` fields if not already present. Consider adding a composite index.

---

### S-02: `DjangoGuestEntryRepository` — Decryption Failure Returns `PII_REDACTED` String

**File:** `infrastructure/identity/django_security_event_repository.py`

**Risk:** The `[REDACTED]` placeholder is a string that could be accidentally stored back to the DB if the domain entity is saved after a failed decryption.

**Fix:** Return `None` instead of a string placeholder, or raise an exception that the caller must handle explicitly.

---

### S-03: `RedisTokenBlacklist` Creates New Client on Every Instantiation

**File:** `infrastructure/identity/shared/security_primitives.py`

```python
class RedisTokenBlacklist(TokenRevocationStore):
    def __init__(self):
        self.client = _get_redis_client()
```

**Fix:** Use `@lru_cache` or a singleton pattern for the Redis client to avoid connection pool exhaustion.

---

### S-04: `DjangoEventOutboxDispatcher` — Outbox Scheduling Failure Logged at DEBUG

**File:** `infrastructure/identity/django_identity_event_outbox.py`

```python
except Exception:
    return  # silently swallowed
```

**Fix:** Log at WARNING level with `exc_info=True` so broken Celery brokers produce visible alerts.

---

### S-05: `VaultKeyProvider` — No Connection Pooling for HTTP Requests

**File:** `infrastructure/identity/encryption/vault_key_provider.py`

```python
self.session = requests.Session()
```

**Risk:** A new `requests.Session()` is created per `VaultKeyProvider` instance. If multiple instances are created (e.g., per request), connection pooling is ineffective.

**Fix:** Share the session at the class level or use a singleton pattern.

---

### S-06: `service_auth.py` — `assert_matching_mac` Uses `hmac.compare_digest` but Accepts Empty String

**File:** `infrastructure/security/service_auth.py`

```python
def assert_matching_mac(*, supplied: str, expected: str) -> None:
    if not supplied or not hmac.compare_digest(supplied, expected):
```

**Risk:** Empty `supplied` is rejected (good), but empty `expected` would fail. If the key is empty, `service_mac` produces a valid HMAC of an empty string — an attacker could forge requests with an empty key.

**Fix:** Validate that the key is non-empty before computing the MAC.

---

### S-07: `DjangoPasswordResetGateway` — `verify_reset_token` Doesn't Check Expiry

**File:** `infrastructure/identity/django_password_reset_gateway.py`

```python
def verify_reset_token(self, raw_token):
    # ... checks JWT decode and DB record, but doesn't check expires_at
```

**Risk:** The JWT `exp` claim is checked by PyJWT decode, but the DB `expires_at` is not validated. If the DB record is stale (not yet marked EXPIRED), the token could be accepted after the DB expiry time.

**Fix:** Add `token_record.expires_at <= now` check in `verify_reset_token`.

---

### S-08: `DjangoIdentityEventOutboxDispatcher` — `_schedule` Silently Swallows Exceptions

**File:** `infrastructure/identity/django_identity_event_outbox.py`

```python
except Exception:
    return
```

**Fix:** Log at WARNING level. The current silent swallow means a broken Celery broker produces zero visibility.

---

### S-09: `django_models.py` — Dynamic Model Loading Pattern

**Files:** All identity adapters use `user_model()`, `identity_session_model()`, etc.

**Risk:** Dynamic model loading (`user_model()`) is used to avoid circular imports, but it makes the code harder to reason about and prevents static type checking.

**Fix:** Acceptable pattern for Django circular import avoidance, but document the rationale clearly in each module.

---

### S-10: `DjangoEventDispatcher` — Lazy Import of Outbox Creates Hidden Dependency

**File:** `infrastructure/adapters/django_event_dispatcher.py` (now re-export)

```python
if outbox is None:
    from infrastructure.events.outbox import DjangoEventOutboxDispatcher

    outbox = DjangoEventOutboxDispatcher()
```

**Fix:** Document this lazy import pattern and ensure it's tested. Consider using dependency injection instead.

---

## 6. Fix Summary Table

| ID | Severity | File | Issue | Fix Effort |
|----|----------|------|-------|------------|
| V-01 | CRITICAL | `django_identity_event_outbox.py` | `vars()` leaks internal state | Low |
| V-02 | CRITICAL | `jwt_token_service.py` | HS256 with shared SECRET_KEY | Medium |
| V-03 | CRITICAL | `django_mfa_recovery_codes.py` | Recovery codes Redis-only | High |
| V-04 | CRITICAL | `service_auth.py`, others | Deprecated `hmac.new` API | Low |
| W-01 | HIGH | `hardened_jwt_authentication.py` | 5 sequential auth calls | Medium |
| W-02 | HIGH | `django_session_revocation.py` | TTL-bounded revocation | Medium |
| W-03 | HIGH | `vault_key_provider.py` | Token in plaintext memory | Low (document) |
| W-04 | HIGH | `django_unit_of_work.py` | Global rollback side effect | Low |
| W-05 | HIGH | `jwt_token_service.py` | Config error in hash function | Low |
| B-01 | HIGH | `hardened_jwt_authentication.py` | Sessionless tokens bypass | Medium |
| B-02 | HIGH | `django_session_revocation.py` | Expired cache = not revoked | Medium |
| B-03 | MEDIUM | `google_oauth_adapter.py` | Per-process JWKS cache | Low (document) |
| B-04 | MEDIUM | `service_auth.py` | SHA-256 for recovery codes | Low |
| G-01 | MEDIUM | `jwt_token_service.py` | God file (350+ lines) | High |
| G-02 | MEDIUM | `google_oauth_adapter.py` | God file (280+ lines) | High |
| G-03 | MEDIUM | `django_user_repository.py` | God file (220+ lines) | Medium |
| G-04 | MEDIUM | `marketplace_projection.py` | God file (180+ lines) | Medium |
| S-01 | LOW | `django_security_event_repository.py` | Missing index hint | Low |
| S-02 | LOW | `django_security_event_repository.py` | PII_REDACTED string risk | Low |
| S-03 | LOW | `security_primitives.py` | Redis client per instantiation | Low |
| S-04 | LOW | `django_identity_event_outbox.py` | Silent exception swallow | Low |
| S-05 | LOW | `vault_key_provider.py` | No connection pooling | Low |
| S-06 | LOW | `service_auth.py` | Empty key MAC forgery | Low |
| S-07 | LOW | `django_password_reset_gateway.py` | Missing expiry check | Low |
| S-08 | LOW | `django_identity_event_outbox.py` | Silent schedule failure | Low |
| S-09 | LOW | All identity adapters | Dynamic model loading | Low (doc) |
| S-10 | LOW | `django_event_dispatcher.py` | Lazy import hidden dep | Low (doc) |
