# Identity API Reference

Base URL: **`/api/django/identity/`**

All endpoints under this prefix are served by the Django application. Every route is registered with an **optional trailing slash** (`/register` and `/register/` behave identically), so clients may use either form without triggering an `APPEND_SLASH` redirect.

Unless otherwise noted, requests and responses use `application/json`.

---

## Authentication & Authorization

| Mechanism | Details |
|---|---|
| Access token | Signed JWT (HS256), passed as `Authorization: Bearer <token>`. Lifetime is `JWT_ACCESS_TOKEN_LIFETIME_MINUTES` (default **15 min**). |
| Refresh token | Rotated on every refresh (`ROTATE_REFRESH_TOKENS=True`, `BLACKLIST_AFTER_ROTATION=True`). Sent as the httpOnly cookie `refresh_token` by default (configurable via `REFRESH_TOKEN_COOKIE_NAME`), or accepted in the JSON body as `refresh`. Lifetime is `JWT_REFRESH_TOKEN_LIFETIME_DAYS` (default **7 days**). |
| MFA temp token | Short-lived challenge grant set as the httpOnly cookie `mfa_temp_token` (default `MFA_TEMP_TOKEN_COOKIE_MAX_AGE` = **180 s**). Also accepted in the JSON body as `temp_token`. |
| OAuth pending-link grant | Set as the httpOnly cookie `oauth_pending_link` (default `PENDING_OAUTH_LINK_COOKIE_MAX_AGE` = **600 s**), or accepted in the JSON body as `grant`. |
| OAuth state | Anti-CSRF state cookie used by the Google flow (server-managed). |
| Step-up | Sensitive operations (2FA disable, recovery codes) require an access token carrying the `step_up` claim, obtained via `POST /auth/step-up`. |

Roles: `planner`, `vendor`, `admin`. Admin-only endpoints require `role == "admin"`.

### Common response envelope

Success:

```json
{
  "success": true,
  "code": "login_completed",
  "message": "Signed in successfully.",
  "data": { }
}
```

Error:

```json
{
  "success": false,
  "code": "invalid_credentials",
  "message": "Invalid email or password.",
  "field_errors": { }
}
```

When a `correlation_id` is attached to the request (correlation middleware), a `request_id` field is added to both envelopes.

### Common error status codes

| Status | Meaning |
|---|---|
| `400` | Validation or domain-rule failure (`field_errors` details the offending fields). |
| `401` | Missing/expired/invalid token or credentials. |
| `403` | Authenticated but not permitted (or step-up required). |
| `404` | Resource not found. |
| `423` | Account locked due to repeated failed sign-in attempts. |
| `429` | Rate limited (see [Rate limits](#rate-limits)). |

---

## Registration & Profile

### POST `/register`

Create a new account. Public.

**Request body**

| Field | Type | Rules |
|---|---|---|
| `email` | string | Valid email, normalized to lowercase. |
| `password` | string | Min 8 chars; must pass `PasswordPolicy` and Django password validators. |
| `first_name` | string | Max 150 chars. |
| `last_name` | string | Max 150 chars. |
| `role` | string | One of `planner`, `vendor`. |

**Responses**

- `201` — `registration_completed`

  ```json
  {
    "success": true,
    "code": "registration_completed",
    "message": "Account created successfully.",
    "data": {
      "user": {
        "id": "9c2c...",
        "email": "user@example.com",
        "first_name": "Jane",
        "last_name": "Doe",
        "role": "planner",
        "is_verified": false
      }
    }
  }
  ```

- `400` — `registration_validation_failed` (validation errors, or `email` already in use: `"Unable to create an account with these details."`)
- `429` — `registration_rate_limited`

**Rate limits:** `REGISTER_IP_RATE` (default `5/hour`) per IP, `REGISTER_EMAIL_DOMAIN_RATE` (default `20/hour`) per email domain.

---

### POST `/login`

Authenticate with email/password. Public. Starts an MFA challenge when 2FA is enabled on the account.

**Request body**

| Field | Type | Rules |
|---|---|---|
| `email` | string | Valid email. |
| `password` | string | — |

**Responses**

- `200` — `login_completed`

  ```json
  {
    "success": true,
    "code": "login_completed",
    "message": "Signed in successfully.",
    "data": {
      "access": "<jwt>",
      "token_type": "Bearer",
      "user": {
        "id": "9c2c...",
        "email": "user@example.com",
        "role": "planner",
        "first_name": "Jane",
        "last_name": "Doe",
        "display_name": "Jane Doe",
        "avatar": null,
        "is_active": true,
        "is_verified": false,
        "has_password": true,
        "requires_password_setup": false,
        "two_factor_enabled": true,
        "is_authenticated": true,
        "onboarding_complete": false
      }
    }
  }
  ```

  Sets the httpOnly `refresh_token` cookie.

- `200` — `mfa_required` (account has 2FA enabled)

  ```json
  {
    "success": true,
    "code": "mfa_required",
    "message": "Two-factor authentication is required.",
    "data": { "requires_2fa": true, "expires_in": 180 }
  }
  ```

  Sets the httpOnly `mfa_temp_token` cookie; the client should now call `POST /2fa/login`.

- `400` — `login_validation_failed`
- `401` — `invalid_credentials` (unknown email, bad password, inactive/suspended accounts, and social-only accounts — the message is deliberately generic to prevent enumeration).
- `401` — `email_verification_required` — the account exists and the presented password is correct, but the email has not been verified yet. This code is only returned *after* a correct password, so it cannot be used to enumerate registered addresses. The login page should route on this code to the verify/resend-verification screen (`POST /email-verification/request` is public and accepts `{"email": ...}`; the token can be completed at `POST/GET /email-verification/verify`).
- `423` — `account_locked` (after repeated failures; `LOGIN_FAILURE_LOCKOUT_THRESHOLD` = 8, window/lock `LOGIN_FAILURE_LOCKOUT_SECONDS` = 900 by default).
- `429` — `login_rate_limited`
- `500` — `mfa_challenge_failed` (MFA challenge could not be started)

**Rate limits:** `LOGIN_IP_RATE` (default `10/min`) per IP, `LOGIN_EMAIL_RATE` (default `5/min`) per email.

---

### GET `/profile` · GET `/users/me`

Return the authenticated user's full profile. The two routes are aliases of the same view.

**Auth:** Bearer access token required.

**Responses**

- `200` — `profile_loaded`

  ```json
  {
    "success": true,
    "code": "profile_loaded",
    "message": "Profile loaded.",
    "data": {
      "user": {
        "id": "9c2c...",
        "email": "user@example.com",
        "role": "planner",
        "first_name": "Jane",
        "last_name": "Doe",
        "display_name": "Jane Doe",
        "avatar": null,
        "is_active": true,
        "is_verified": false,
        "has_password": true,
        "requires_password_setup": false,
        "two_factor_enabled": false,
        "is_authenticated": true,
        "onboarding_complete": false,
        "created_at": "2026-01-01T12:00:00+00:00",
        "last_login": "2026-02-01T09:30:00+00:00"
      }
    }
  }
  ```

- `404` — `profile_not_found`
- `401` — unauthenticated

---

### PATCH `/profile`

Update `first_name` / `last_name`. Partial updates allowed.

**Auth:** Bearer access token required.

**Request body** (both fields optional)

| Field | Type | Rules |
|---|---|---|
| `first_name` | string | Max 150 chars. |
| `last_name` | string | Max 150 chars. |

**Responses**

- `200` — `profile_updated` (body same shape as `GET /profile`)
- `400` — `profile_validation_failed` / `profile_update_failed`
- `401` — unauthenticated

---

## Password Management

### POST `/change-password`

Change the current user's password. Clears auth cookies on success (the client must re-authenticate).

**Auth:** Bearer access token required.

**Request body**

| Field | Type | Rules |
|---|---|---|
| `current_password` | string | Must match the account's current password. |
| `new_password` | string | Min 8 chars; must pass policy and validators; must not be a recently used password (password-history enforcement). |

**Responses**

- `200` — `password_changed`
- `400` — `password_change_validation_failed` (validation or `"Choose a password you have not used recently."`), or `invalid_credentials` (`"Invalid current password."`)
- `429` — `password_change_rate_limited`

**Rate limits:** `PASSWORD_CHANGE_IP_RATE` (default `10/min`) per IP, `PASSWORD_CHANGE_USER_RATE` (default `5/hour`) per user.

---

### POST `/auth/step-up`

Re-authenticate with the account password to obtain a **step-up access token** (5-minute lifetime) granting access to sensitive operations (2FA disable, recovery-code generation). This does **not** mint a new refresh grant.

**Auth:** Bearer access token required.

**Request body**

| Field | Type | Rules |
|---|---|---|
| `password` | string | Must match the account's password. |

**Responses**

- `200` — `step_up_granted`

  ```json
  {
    "success": true,
    "code": "step_up_granted",
    "message": "Re-authentication successful.",
    "data": { "access": "<jwt-with-step-up>", "token_type": "Bearer", "expires_in": 300 }
  }
  ```

  Use this `access` token (not the original) for subsequent step-up-protected calls.

- `400` — `step_up_validation_failed` or `invalid_credentials` (`"Invalid password."`)
- `401` — `authentication_required` (malformed bearer token)
- `429` — `step_up_access_rate_limited`

**Rate limits:** `STEP_UP_ACCESS_IP_RATE` (default `10/min`) per IP, `STEP_UP_ACCESS_USER_RATE` (default `5/hour`) per user.

---

### POST `/setup-password`

Set a first password on an account that was created without one (e.g. Google OAuth signup, where `requires_password_setup` is true). This is the session-revoking variant: on success it clears auth cookies so the user signs in again with the new password.

**Auth:** Bearer access token required.

**Request body**

| Field | Type | Rules |
|---|---|---|
| `password` | string | Min 8 chars; must pass policy and validators; must not reuse a recent password. |

**Responses**

- `200` — `password_setup_completed`

  ```json
  {
    "success": true,
    "code": "password_setup_completed",
    "message": "Password set successfully.",
    "data": {
      "user": { "...": "full profile" },
      "role": "planner",
      "next_path": "/dashboard",
      "requires_password_setup": false,
      "vendor_profile": null
    }
  }
  ```

- `400` — `password_setup_validation_failed`
- `429` — `password_change_rate_limited`

**Rate limits:** same as `POST /change-password`.

---

### POST `/forgot-password`

Request a password-reset email. **Always** returns `202` with a generic message (even for unknown emails) to prevent account enumeration.

**Request body**

| Field | Type | Rules |
|---|---|---|
| `email` | string | Valid email. |

**Responses**

- `202` — `password_reset_email_queued`

  ```json
  {
    "success": true,
    "code": "password_reset_email_queued",
    "message": "If an account exists for that email, password reset instructions have been sent.",
    "data": {},
    "detail": "If an account exists for that email, password reset instructions have been sent."
  }
  ```

- `400` — `password_recovery_validation_failed`
- `429` — `password_recovery_rate_limited`

**Rate limits:** `FORGOT_PASSWORD_IP_RATE` (default `5/min`) per IP, `FORGOT_PASSWORD_EMAIL_RATE` (default `3/hour`) per email.

---

### POST `/reset-password`

Complete a password reset with the token from the reset email. Consumes the token; clears auth cookies on success.

**Request body**

| Field | Type | Rules |
|---|---|---|
| `token` | string | Required. Alias `reset_token` is also accepted. |
| `new_password` | string | Required. Alias `password` is also accepted. Min 8 chars. |

**Responses**

- `200` — `password_reset_completed`

  ```json
  {
    "success": true,
    "code": "password_reset_completed",
    "message": "Password updated successfully.",
    "data": { "status": "password_reset" },
    "status": "password_reset"
  }
  ```

- `400` — `password_reset_validation_failed` (missing fields, weak password, or `"Choose a password you have not used recently."`), or `password_reset_token_invalid` (`"This reset link has expired or is invalid."`)
- `429` — `password_reset_rate_limited`

**Rate limits:** `RESET_PASSWORD_IP_RATE` (default `10/min`) per IP, `RESET_PASSWORD_TOKEN_RATE` (default `5/hour`) per token.

---

## Email Verification

### POST `/email-verification/request`

Send the verification email for an account's address.

**Auth:** Optional. Two modes:

- **Public (by email):** pass `{"email": "..."}` in the body. Answers a generic
  `202` whether or not an unverified account owns the address (anti-enumeration).
  This is the recovery path for new accounts whose verification email was missed
  or failed to dispatch — such accounts cannot obtain a session until verified.
- **Authenticated:** no body needed; verifies the session user's address.

**Body parameters**

| Parameter | Type | Notes |
|---|---|---|
| `email` | string | Optional. Address to send the verification email to (public mode). |

**Responses**

- `202` — `email_verification_requested`
- `400` — `email_verification_request_failed`
- `429` — `email_verification_rate_limited`

**Rate limits:** `EMAIL_VERIFICATION_IP_RATE` (default `5/min`) per IP, `EMAIL_VERIFICATION_EMAIL_RATE` (default `3/hour`) per user email.

---

### POST `/email-verification/{challenge_id}/resend`

Resend the verification email for a specific challenge.

**Auth:** Bearer access token required.

**Path parameters**

| Parameter | Type | Notes |
|---|---|---|
| `challenge_id` | UUID | The verification challenge ID. |

**Responses**

- `202` — `email_verification_resent`
- `404` — `email_verification_not_found`
- `429` — `email_verification_resend_too_soon` (per-challenge cooldown) or `email_verification_rate_limited`

---

### POST/GET `/email-verification/verify`

Complete email verification using the signed token delivered in the
verification email. **No auth required** — newly registered accounts are
unverified and cannot obtain a session until their email is verified, so this
endpoint is the only way an unverified account can reach the `ACTIVE` status
that login requires. The token is accepted either in the POST JSON body
(`{"token": "..."}`) or as a GET query parameter (`?token=...`) so a plain
email link works in a browser.

**Body/query parameters**

| Parameter | Type | Notes |
|---|---|---|
| `token` | string | Signed email-verification token from the email. |

**Responses**

- `200` — `email_verified`
- `400` — `email_verification_invalid` (missing, expired, or invalid token)
- `429` — `email_verification_rate_limited`

---

## Token & Session Management

### POST `/refresh`

Rotate the refresh token and mint a new access token. The refresh token is read from the httpOnly `refresh_token` cookie or from the body field `refresh`. On success a **new** refresh cookie is set (rotation).

**Auth:** none (refresh token is the credential). Requires passing the [cookie-session origin protection check](#origin-protection-for-cookie-sessions).

**Request body** (optional if cookie is present)

| Field | Type | Rules |
|---|---|---|
| `refresh` | string | Current refresh token. |

**Responses**

- `200` — `token_refreshed`

  ```json
  {
    "success": true,
    "code": "token_refreshed",
    "message": "Session refreshed.",
    "data": { "access": "<jwt>", "user": { "...": "bootstrap user payload" } }
  }
  ```

- `401` — `refresh_token_missing` / `refresh_token_invalid`
- `403` — `cookie_session_forbidden`
- `429` — `token_refresh_rate_limited`

**Rate limits:** `TOKEN_REFRESH_IP_RATE` (default `30/min`) per IP, `TOKEN_REFRESH_FINGERPRINT_RATE` (default `120/hour`) per token fingerprint.

---

### POST `/revoke`

Revoke the current session (logout). Idempotent: succeeds even if the token is already invalid or missing.

**Auth:** none (refresh token is the credential). Requires passing the [origin protection check](#origin-protection-for-cookie-sessions).

**Request body** (optional if cookie is present)

| Field | Type | Rules |
|---|---|---|
| `refresh` | string | Refresh token to revoke. |

**Responses**

- `200` — `session_revoked` (`"Signed out successfully."`); clears auth cookies
- `403` — `cookie_session_forbidden`
- `429` — `token_revoke_rate_limited`

**Rate limits:** `TOKEN_REVOKE_IP_RATE` (default `20/min`) per IP, `TOKEN_REVOKE_FINGERPRINT_RATE` (default `60/hour`) per token fingerprint.

---

### GET `/sessions`

List the authenticated user's active sessions, marking the current one.

**Auth:** Bearer access token required.

**Responses**

- `200` — `active_sessions_loaded`

  ```json
  {
    "success": true,
    "code": "active_sessions_loaded",
    "message": "Active sessions loaded.",
    "data": { "sessions": [ { "session_id": "9c2c...", "token_family": "...", "is_current": true } ] }
  }
  ```

- `429` — `session_management_rate_limited`

**Rate limits:** `SESSION_MANAGEMENT_IP_RATE` (default `30/min`) per IP, `SESSION_MANAGEMENT_USER_RATE` (default `60/hour`) per user.

---

### POST `/sessions/{session_id}/revoke`

Revoke a specific session. If the session is the caller's current session, auth cookies are cleared.

**Auth:** Bearer access token required.

**Path parameters**

| Parameter | Type | Notes |
|---|---|---|
| `session_id` | UUID | Session to revoke. |

**Responses**

- `200` — `session_revoked`

  ```json
  { "success": true, "code": "session_revoked", "message": "Session revoked.", "data": { "revoked_count": 1 } }
  ```

- `429` — `session_management_rate_limited`

---

### POST `/sessions/revoke-other`

Revoke all sessions except the current one.

**Auth:** Bearer access token required.

**Responses**

- `200` — `other_sessions_revoked`

  ```json
  { "success": true, "code": "other_sessions_revoked", "message": "Other sessions revoked.", "data": { "revoked_count": 2 } }
  ```

- `400` — `current_session_required` (current session could not be identified)
- `429` — `session_management_rate_limited`

---

## Two-Factor Authentication (TOTP)

### POST `/2fa/enable`

Begin TOTP enrollment. Returns the shared secret, provisioning URI, and a base64 PNG QR code for the authenticator app.

**Auth:** Bearer access token required.

**Responses**

- `200` — `mfa_setup_started`

  ```json
  {
    "success": true,
    "code": "mfa_setup_started",
    "message": "Two-factor setup started.",
    "data": {
      "enrollment_id": "9c2c...",
      "secret": "JBSWY3DPEHPK3PXP",
      "provisioning_uri": "otpauth://totp/LinkaPro:user@example.com?secret=...&issuer=LinkaPro",
      "qr_code_base64": "<base64-encoded PNG>"
    }
  }
  ```

- `400` — `mfa_setup_failed`
- `429` — `mfa_rate_limited`

**Rate limits:** `TWO_FACTOR_ENROLLMENT_RATE` (per user + IP) via the `two_factor_enrollment` scope.

---

### POST `/2fa/verify-setup`

Confirm enrollment by submitting a valid TOTP code; activates 2FA on the account.

**Auth:** Bearer access token required.

**Request body**

| Field | Type | Rules |
|---|---|---|
| `token` | string | 6-digit TOTP code. |

**Responses**

- `200` — `mfa_enabled`
- `400` — `mfa_setup_validation_failed` or `mfa_setup_verification_failed` (`"Invalid verification code."`)
- `429` — `mfa_rate_limited`

---

### POST `/2fa/login`

Complete a login interrupted by `mfa_required`. The temp token is read from the `mfa_temp_token` cookie or from the body field `temp_token`.

**Request body**

| Field | Type | Rules |
|---|---|---|
| `temp_token` | string | MFA challenge grant (from the cookie or body). |
| `token` | string | 6-digit TOTP code. |

**Responses**

- `200` — `mfa_login_completed` (same shape as `login_completed`, includes `access`, `token_type`, `user`; sets `refresh_token` cookie; clears `mfa_temp_token` cookie)
- `400` — `mfa_validation_failed`
- `401` — `invalid_mfa_code` (`"Invalid verification code."`) or `invalid_mfa_session` (temp token expired — sign in again)
- `429` — `mfa_rate_limited` (throttle or progressive lockout after `MFA_FAILURE_LOCKOUT_THRESHOLD` = 5 failures; lock for `MFA_FAILURE_LOCKOUT_SECONDS` = 900 by default)
- `423` — `account_locked`

**Rate limits:** `TWO_FACTOR_IP_RATE` (default `10/min`) per IP, `TWO_FACTOR_TEMP_TOKEN_RATE` (default `5/min`) per temp token.

---

### POST `/2fa/disable`

Disable two-factor authentication.

**Auth:** Bearer access token with a fresh `step_up` claim (obtain via `POST /auth/step-up`).

**Responses**

- `200` — `mfa_disabled`
- `400` — `mfa_disable_failed`
- `403` — `step_up_required` (`"Re-authentication is required to continue."`)

---

### POST `/2fa/recovery-codes`

Generate a fresh set of one-time recovery codes for the current MFA configuration (e.g. after enrollment).

**Auth:** Bearer access token with a fresh `step_up` claim.

**Request body** (optional)

| Field | Type | Rules |
|---|---|---|
| `count` | integer | 1–20, default `10`. |

**Responses**

- `200` — `recovery_codes_generated`

  ```json
  { "success": true, "code": "recovery_codes_generated", "message": "Recovery codes generated.", "data": { "codes": ["9f86d081884c7d65-9a21a3f5b0c4e8d7", "..."] } }
  ```

  Codes are shown exactly once — store them client-side.

- `400` — `recovery_codes_validation_failed`
- `403` — `step_up_required`

---

### POST `/2fa/recovery-codes/regenerate`

Replace all existing recovery codes with a new set (invalidates the previous set).

**Auth:** Bearer access token with a fresh `step_up` claim.

**Request body** (optional): `count` (1–20, default `10`).

**Responses**

- `200` — `recovery_codes_regenerated` (same shape as generation)
- `400` — `recovery_codes_validation_failed`
- `403` — `step_up_required`

---

## Google OAuth

### GET `/auth/google`

Start the Google sign-in flow. Redirects (302) to Google's authorization URL and sets the OAuth state cookie.

**Query parameters**

| Parameter | Type | Notes |
|---|---|---|
| `role` | string | Optional signup role for new accounts. Must be an allowed signup role (e.g. `planner`, `vendor`); otherwise the user is redirected to the frontend error page with `reason=invalid_role`. |

**Behavior**

- `302` → Google authorization URL (with state cookie) on success.
- `302` → `{FRONTEND_URL}/auth/error?reason=...` for invalid role or OAuth misconfiguration (`reason=invalid_role` / `oauth_not_configured`).

**Rate limits:** `GOOGLE_OAUTH_IP_RATE` (default `20/min`) per IP.

---

### GET `/auth/google/callback`

Google redirects here after the user authorizes. Handles the full login/link decision and redirects back to the frontend.

**Query parameters (Google-provided)**

| Parameter | Type | Notes |
|---|---|---|
| `code` | string | Authorization code (required; missing → `reason=missing_code`). |
| `state` | string | Must match the issued state cookie (mismatch → `reason=oauth_failed`). |
| `error` | string | Google-reported error → redirected through with the same reason. |

**Redirect outcomes**

| Destination | When |
|---|---|
| `{FRONTEND_URL}/auth/success` | New signup or successful login. Sets `refresh_token` cookie. |
| `{FRONTEND_URL}/auth/2fa` | Account requires 2FA. Sets `mfa_temp_token` cookie; continue with `POST /2fa/login`. |
| `{FRONTEND_URL}/auth/confirm-google-link` | Linking a brand-new Google identity to an existing password account requires the account owner's password. Sets `oauth_pending_link` cookie; continue with `POST /auth/google/confirm-link`. |
| `{FRONTEND_URL}/auth/error?reason=email_verification_required` | The matched account has not verified its email yet. The frontend should route on this reason to the verify/resend-verification screen (same as the `email_verification_required` login error). |
| `{FRONTEND_URL}/auth/error?reason=...` | Any other failure (e.g. `oauth_failed`, `oauth_step_up_required`, `missing_code`, Google `error`). |

**Rate limits:** `GOOGLE_OAUTH_IP_RATE` (default `20/min`) per IP.

---

### POST `/auth/google/confirm-link`

Complete a deferred Google auto-link by proving ownership of the existing account's password.

**Request body**

| Field | Type | Rules |
|---|---|---|
| `grant` | string | Pending-link grant. Read from the `oauth_pending_link` cookie if omitted from the body. |
| `password` | string | Password of the existing account being linked to. |

**Responses**

- `200` — `google_link_confirmed` (signed in; `access`, `token_type`, `user`; sets `refresh_token` cookie; clears the pending-link cookie)
- `200` — `mfa_required` (account has 2FA; sets `mfa_temp_token` cookie; continue with `POST /2fa/login`)
- `400` — `oauth_link_validation_failed` or `oauth_link_failed` (`"Unable to link this Google account. Please try again."`)
- `401` — `oauth_link_expired` (`"This Google sign-in link has expired. Please sign in with Google again."`) or `invalid_credentials`
- `500` — `mfa_challenge_failed`

**Rate limits:** `GOOGLE_OAUTH_IP_RATE` (default `20/min`) per IP.

---

## Account Administration (Admin only)

All endpoints in this section require `role == "admin"` (403 otherwise). Failed lookups return `404`, authorization failures `403`, and validation failures `400` with code `account_administration_validation_failed`. A generic `account_administration_failed` covers unexpected errors.

The `reason` fields accept free text but are validated as a `SecurityReason` (e.g. non-empty, sane length).

### POST `/users/{user_id}/assign-role`

**Path parameters:** `user_id` (UUID).

**Request body**

| Field | Type | Rules |
|---|---|---|
| `new_role` | string | One of `planner`, `vendor`, `admin`. |
| `reason` | string | Optional. |

**Responses:** `200` — `role_assigned`; `400`/`403`/`404` as above.

---

### POST `/users/{user_id}/suspend`

**Path parameters:** `user_id` (UUID).

**Request body**

| Field | Type | Rules |
|---|---|---|
| `reason` | string | Required. |

**Responses:** `200` — `account_suspended`; `400`/`403`/`404` as above.

---

### POST `/users/{user_id}/reactivate`

**Path parameters:** `user_id` (UUID).

**Request body**

| Field | Type | Rules |
|---|---|---|
| `reason` | string | Optional. |

**Responses:** `200` — `account_reactivated`; `400`/`403`/`404` as above.

---

### POST `/users/{user_id}/unlock`

Clear an account's sign-in lockout.

**Path parameters:** `user_id` (UUID).

**Request body**

| Field | Type | Rules |
|---|---|---|
| `reason` | string | Optional. |

**Responses:** `200` — `account_unlocked`; `400`/`403`/`404` as above.

---

## Origin protection for cookie-session requests

`POST /refresh` and `POST /revoke` (and other cookie-authenticated flows) are guarded by a cookie-session origin check. Requests that fail the check receive:

```json
{
  "success": false,
  "code": "cookie_session_forbidden",
  "message": "Session request blocked by origin protection.",
  "field_errors": {}
}
```

with status `403`. This protects the httpOnly refresh-token cookie from cross-site request forgery.

---

## Rate limits

Rate limits are enforced with Redis-backed throttles and are configurable via environment variables. Requests that exceed a limit return `429` with a `*_rate_limited` code.

| Endpoint(s) | Scope(s) | Env vars (defaults) |
|---|---|---|
| `POST /register` | IP, email domain | `REGISTER_IP_RATE` (`5/hour`), `REGISTER_EMAIL_DOMAIN_RATE` (`20/hour`) |
| `POST /login` | IP, email | `LOGIN_IP_RATE` (`10/min`), `LOGIN_EMAIL_RATE` (`5/min`) |
| `POST /forgot-password` | IP, email | `FORGOT_PASSWORD_IP_RATE` (`5/min`), `FORGOT_PASSWORD_EMAIL_RATE` (`3/hour`) |
| `POST /reset-password` | IP, token | `RESET_PASSWORD_IP_RATE` (`10/min`), `RESET_PASSWORD_TOKEN_RATE` (`5/hour`) |
| `POST /2fa/*` login/verify | IP, temp token | `TWO_FACTOR_IP_RATE` (`10/min`), `TWO_FACTOR_TEMP_TOKEN_RATE` (`5/min`) |
| `POST /2fa/enable`, `/verify-setup` | user+IP | `TWO_FACTOR_ENROLLMENT_RATE` (`5/min`) |
| `POST /refresh` | IP, fingerprint | `TOKEN_REFRESH_IP_RATE` (`30/min`), `TOKEN_REFRESH_FINGERPRINT_RATE` (`120/hour`) |
| `POST /revoke` | IP, fingerprint | `TOKEN_REVOKE_IP_RATE` (`20/min`), `TOKEN_REVOKE_FINGERPRINT_RATE` (`60/hour`) |
| `/sessions*` | IP, user | `SESSION_MANAGEMENT_IP_RATE` (`30/min`), `SESSION_MANAGEMENT_USER_RATE` (`60/hour`) |
| `POST /change-password`, `/setup-password` | IP, user | `PASSWORD_CHANGE_IP_RATE` (`10/min`), `PASSWORD_CHANGE_USER_RATE` (`5/hour`) |
| `POST /auth/step-up` | IP, user | `STEP_UP_ACCESS_IP_RATE` (`10/min`), `STEP_UP_ACCESS_USER_RATE` (`5/hour`) |
| `POST /email-verification/*` | IP, email | `EMAIL_VERIFICATION_IP_RATE` (`5/min`), `EMAIL_VERIFICATION_EMAIL_RATE` (`3/hour`) |
| `/auth/google*`, `/auth/google/confirm-link` | IP | `GOOGLE_OAUTH_IP_RATE` (`20/min`) |

In addition to throttles, progressive lockouts apply:

- **Login:** `LOGIN_FAILURE_LOCKOUT_THRESHOLD` (8) failures within the window → locked for `LOGIN_FAILURE_LOCKOUT_SECONDS` (900 s); returns `423 account_locked`.
- **MFA:** `MFA_FAILURE_LOCKOUT_THRESHOLD` (5) failures → locked for `MFA_FAILURE_LOCKOUT_SECONDS` (900 s); returns `429 mfa_rate_limited`.
- **Email verification resend:** per-challenge cooldown → `429 email_verification_resend_too_soon`.

---

## Cookie reference

| Cookie | Endpoint(s) that set it | Purpose |
|---|---|---|
| `refresh_token` | `POST /login`, `POST /2fa/login`, `POST /refresh`, Google callback, `POST /auth/google/confirm-link` | httpOnly refresh token (rotated each refresh). Cleared on logout/password change. |
| `mfa_temp_token` | `POST /login` (MFA required), Google callback (2FA), `POST /auth/google/confirm-link` | httpOnly MFA challenge grant (~180 s). |
| `oauth_pending_link` | Google callback (link needs confirmation) | httpOnly pending OAuth-link grant (~600 s). |
| OAuth state cookie | `GET /auth/google` | Server-issued anti-CSRF state for the OAuth round trip. |

Cookie names are configurable via `*_COOKIE_NAME` settings (see `interface/identity/shared/cookies.py`).

---

## Token claim reference

The access token carries (among others):

| Claim | Meaning |
|---|---|
| `user_id` | Account ID. |
| `role` | Account role (`planner`/`vendor`/`admin`). |
| `env` | Token environment (`TOKEN_ENV`); guards cross-environment replay. |
| `step_up` | Boolean; true for tokens minted by `POST /auth/step-up` or after completing an MFA login. Required for 2FA-disable and recovery-code endpoints. |
| `family` / session id | Token family / session linkage for revocation. |
| `auth_token_version` | Version used to invalidate tokens after password changes. |
