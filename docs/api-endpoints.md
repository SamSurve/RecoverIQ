# RecoverIQ API Endpoints

## Module 2: Authentication & Role-Based Access

All protected endpoints expect `Authorization: Bearer <access_token>`. Access tokens expire after `min(ACCESS_TOKEN_EXPIRE_MINUTES, IDLE_TIMEOUT_MINUTES)` (default: `15` minutes) unless refreshed via `POST /auth/refresh`.

| Method | Path | Auth / Roles | Description |
|--------|------|--------------|-------------|
| `POST` | `/auth/login` | Public | Authenticate with `{username, password}`. Returns `{access_token, token_type, expires_in, user}`. Locks account for 15 minutes after 5 failed attempts (`HTTP 423`). Writes `LOGIN_SUCCESS`, `LOGIN_FAILED`, or `ACCOUNT_LOCKED` to `audit_logs`. |
| `POST` | `/auth/logout` | Any authenticated | Revokes the caller's token `jti` in `revoked_tokens` and records `LOGOUT` in `audit_logs`. |
| `POST` | `/auth/refresh` | Any authenticated (unexpired, unrevoked) | Issues a fresh Bearer JWT to extend the active session idle window. |
| `GET` | `/auth/me` | Any authenticated | Returns the current user's profile (`id`, `username`, `full_name`, `role`, `pin_codes`, `last_login_at`). Never returns `password_hash`. |
| `GET` | `/auth/test/agent` | `AGENT`, `L2_MANAGER`, `L1_MANAGER`, `EXECUTIVE` | RBAC smoke-test route returning caller role and `visible_user_count`. |
| `GET` | `/auth/test/manager` | `L2_MANAGER`, `L1_MANAGER`, `EXECUTIVE` | RBAC smoke-test route returning caller role and `visible_user_count`. |
| `GET` | `/auth/test/executive` | `EXECUTIVE` | RBAC smoke-test route returning caller role and `visible_user_count`. |

### Error Codes
- `401 Unauthorized`: Invalid credentials (generic `"Invalid username or password."`), missing/malformed token, expired token, revoked token, or inactive user.
- `403 Forbidden`: Authenticated user lacks the required role.
- `423 Locked`: Account is temporarily locked after repeated failed login attempts.

### Audit Events Logged (Hash-Chained)
- `LOGIN_SUCCESS`
- `LOGIN_FAILED` (generic reason tag; never includes passwords)
- `ACCOUNT_LOCKED`
- `LOGOUT` (never includes JWT token strings)
