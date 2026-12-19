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
| `POST` | `/cases/intake` | `L2_MANAGER`, `L1_MANAGER`, `EXECUTIVE` | Upload a `.csv` file (`multipart/form-data`, field `file`). Optional query flag `auto_route=true` runs routing and allocation immediately after intake. Validates each row (skips bad rows with row number and reason), upserts borrower (`phone + full_name`) and loan account (`account_number`), enforces one case per account (updates + re-scores existing accounts, counting `duplicates_blocked`), sets `is_default` from `config_settings.default_missed_emis`, and appends a `risk_scores` history row (`model_version="rules-v1"`). Returns `{created, updated, skipped, duplicates_blocked, allocation}`. |
| `GET` | `/cases` | Any authenticated | Ranked case queue sorted by `risk_score DESC` (`NULLS LAST`). Query filters: `status`, `min_score` (`0-100`), `pin_code`, `is_default`, `page` (`>=1`), `page_size` (`1-100`). Visibility: `AGENT` sees own assigned cases only; `L2_MANAGER`/`L1_MANAGER` see team tree + unassigned cases; `EXECUTIVE` sees all. |
| `GET` | `/cases/{id}` | Any authenticated (same visibility guard) | Case detail including masked borrower profile, loan account metrics, latest risk score + reasons, and append-only `score_history`. Returns `404` if missing, `403` if outside caller visibility. |

### CSV Columns (`backend/seed/sample_cases.csv` — Demo Data)
`account_number, full_name, phone, email, address, city, state, pin_code, preferred_language, loan_amount, emi_amount, overdue_amount, missed_emis, dpd, last_payment_date, broken_promises`

### Audit Events Logged (Module 3, No PII)
- `CASE_INTAKE` (summary counts only)
- `CASE_CREATED`
- `CASE_UPDATED`
- `SCORE_CALCULATED` (`score`, `band`, `model_version`)

---

## Module 4: Channel Routing, Allocation, Reassignment & Workload Balancing

Routing thresholds and capacity limits are stored in `config_settings` (`field_score_threshold=50`, `max_cases_per_agent=25`, `dpd_buckets=1-30,31-60,61-90,90+`).

| Method | Path | Auth / Roles | Description |
|--------|------|--------------|-------------|
| `POST` | `/allocation/run` | `L2_MANAGER`, `L1_MANAGER`, `EXECUTIVE` | Routes all `NEW` unrouted cases (`risk_score >= field_score_threshold` → `FIELD`, else `DIGITAL` with no agent and status `NEW`). Allocates `FIELD` cases in `risk_score DESC` order to active visible agents covering the case pin code, choosing lowest open workload (`ASSIGNED`, `IN_PROGRESS`, `PROMISE_MADE`, `DISPUTED`), tie-broken by higher performance score (neutral `0.5` with no history) then lowest user ID. Returns `{routed_field, routed_digital, allocated, unassigned}`. |
| `POST` | `/cases/{id}/reassign` | `L2_MANAGER`, `L1_MANAGER`, `EXECUTIVE` | Body `{agent_id, reason}`. Validates target is an active `AGENT` inside caller's visible team and under `max_cases_per_agent` (`409` if full, `403` if outside team). Also checks caller can manage the case's current owner. Appends a new `allocations` row without editing history. |
| `GET` | `/allocation/workload` | `L2_MANAGER`, `L1_MANAGER`, `EXECUTIVE` | Per visible active agent: `open_cases`, `capacity`, `available`, `utilization_pct`, `performance_score`, `pin_codes`, and `dpd_buckets` counts. |
| `GET` | `/allocation/unassigned` | `L2_MANAGER`, `L1_MANAGER`, `EXECUTIVE` | Lists `FIELD` cases with no assigned agent plus live reason (`NO_AGENT_FOR_PIN`, `AGENTS_AT_CAPACITY`, or `READY_FOR_ALLOCATION`). |
| `GET` | `/cases/{id}/allocations` | Any authenticated (case visibility guard) | Chronological immutable allocation history for one case (`404` if missing, `403` if outside caller visibility). |
| `GET` | `/config/routing` | `L1_MANAGER`, `EXECUTIVE` | Returns `{field_score_threshold, max_cases_per_agent, dpd_buckets}`. |
| `PUT` | `/config/routing` | `L1_MANAGER`, `EXECUTIVE` | Updates `field_score_threshold` (`0-100`) and/or `max_cases_per_agent` (`1-500`), audited via `CONFIG_CHANGED`. Returns `400` if empty body. |

### Audit Events Logged (Module 4, No PII)
- `CASE_ROUTED` (`channel`, `score`, `threshold`, readable `reason`)
- `CASE_ALLOCATED` (`agent_id`, `agent_username`, `pin_code`, `dpd_bucket`, `workload_before`, `performance_score`, `reason`)
- `CASE_REASSIGNED` (`previous_agent_id`, `new_agent_id`, `new_agent_username`, `reason`)
- `ALLOCATION_FAILED` (`reason`, `pin_code`, `dpd_bucket`, `max_cases_per_agent`)
- `CONFIG_CHANGED` (`key`, `old_value`, `new_value`)

---

## Module 5: Agent Actions, Timeline & Summary (CORS Enabled)

Backend CORS reads comma-separated `CORS_ORIGINS` from `.env` (default: `http://localhost:5173,http://127.0.0.1:5173`).

| Method | Path | Auth / Roles | Description |
|--------|------|--------------|-------------|
| `POST` | `/cases/{id}/visits` | `AGENT` only (own assigned cases) | Body `{latitude, longitude, outcome, notes}`. Validates `latitude` (`-90..90`) and `longitude` (`-180..180`), stores server UTC `checkin_time` in `visits`, and moves `ASSIGNED` → `IN_PROGRESS` on the first visit. Returns `403` for managers or unassigned/other agents' cases, `404` if missing. |
| `POST` | `/cases/{id}/calls` | `AGENT` only (own assigned cases) | Body `{outcome, notes}`. Stores a `contact_attempts` row with `channel=CALL`, `status=SENT`, and server UTC `sent_at`. Returns `403` for managers or other agents' cases, `404` if missing. |
| `GET` | `/cases/{id}/timeline` | Any authenticated (same visibility guard as `GET /cases/{id}`) | Merged, chronological list (`timestamp ASC`) of `SCORE`, `ALLOCATION`, `VISIT`, and `CALL` events for the case, including GPS coordinates on visit entries. |
| `GET` | `/agent/summary` | `AGENT` only | Returns `{open_cases, high_risk_count, visits_today, calls_today}` for the logged-in agent (today computed in UTC; high risk is `risk_score >= 60`). |

### Audit Events Logged (Module 5, No PII or Notes Text)
- `VISIT_CHECKIN` (`visit_id`, `outcome`, `has_gps`, `status_before`, `status_after`)
- `CALL_LOGGED` (`contact_id`, `channel`, `outcome`)
