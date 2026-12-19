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

---

## Module 3: Case Intake, Risk Scoring & Ranked Queue

All `/cases` endpoints require a valid Bearer JWT. Phones are masked (`98XXXXX210`) in all responses.

| Method | Path | Auth / Roles | Description |
|--------|------|--------------|-------------|
| `POST` | `/cases/intake` | `L2_MANAGER`, `L1_MANAGER`, `EXECUTIVE` | Upload a `.csv` file (`multipart/form-data`, field `file`). Validates each row (skips bad rows with row number and reason), upserts borrower (`phone + full_name`) and loan account (`account_number`), enforces one case per account (updates + re-scores existing accounts, counting `duplicates_blocked`), sets `is_default` from `config_settings.default_missed_emis`, and appends a `risk_scores` history row (`model_version="rules-v1"`). Returns `{created, updated, skipped, duplicates_blocked}`. |
| `GET` | `/cases` | Any authenticated | Ranked case queue sorted by `risk_score DESC` (`NULLS LAST`). Query filters: `status`, `min_score` (`0-100`), `pin_code`, `is_default`, `page` (`>=1`), `page_size` (`1-100`). Visibility: `AGENT` sees own assigned cases only; `L2_MANAGER`/`L1_MANAGER` see team tree + unassigned cases; `EXECUTIVE` sees all. |
| `GET` | `/cases/{id}` | Any authenticated (same visibility guard) | Case detail including masked borrower profile, loan account metrics, latest risk score + reasons, and append-only `score_history`. Returns `404` if missing, `403` if outside caller visibility. |

### CSV Columns (`backend/seed/sample_cases.csv` — Demo Data)
`account_number, full_name, phone, email, address, city, state, pin_code, preferred_language, loan_amount, emi_amount, overdue_amount, missed_emis, dpd, last_payment_date, broken_promises`

### Audit Events Logged (Module 3, No PII)
- `CASE_INTAKE` (summary counts only)
- `CASE_CREATED`
- `CASE_UPDATED`
- `SCORE_CALCULATED` (`score`, `band`, `model_version`)
