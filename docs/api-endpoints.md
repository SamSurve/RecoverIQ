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
| `GET` | `/cases` | Any authenticated | Ranked case queue sorted by `risk_score DESC` (`NULLS LAST`), tie-broken by `dpd DESC`, `overdue_amount DESC`, `id ASC`. Query filters: `status`, `min_score` (`0-100`), `pin_code`, `is_default`, `page` (`>=1`), `page_size` (`1-100`). Visibility: `AGENT` sees own assigned cases only; `L2_MANAGER`/`L1_MANAGER` see team tree + unassigned cases; `EXECUTIVE` sees all. |
| `GET` | `/cases/{id}` | Any authenticated (same visibility guard) | Case detail including masked borrower profile (`AGENT` receives masked `email` as `a*****@domain` and `address` as city + pin code only; managers keep fuller view until Module 9), loan account metrics, computed `amount_paid` / `amount_due` / `payment_summary`, latest risk score + reasons, and append-only `score_history`. Returns `404` if missing, `403` if outside caller visibility. |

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

---

## Module 6: Digital Nudges & Payments (MOCK Providers)

All outbound channels (`WHATSAPP`, `SMS`, `EMAIL`) and payment gateways are **MOCK** implementations clearly labelled `is_mock: true`. Rules (`quiet_hours_start=20:00`, `quiet_hours_end=08:00`, `timezone=Asia/Kolkata`, `max_contacts_per_week=3`, `nudge_channels_order=WHATSAPP,SMS,EMAIL`, `payment_link_ttl_hours=72`) load from `config_settings`.

### Nudges & Contact History
| Method | Path | Auth / Roles | Description |
|--------|------|--------------|-------------|
| `POST` | `/cases/{id}/nudges` | `L2_MANAGER`, `L1_MANAGER`, `EXECUTIVE` (case visibility) | Body `{channel?, at?}`. Evaluates eligibility (`PAID`/`CLOSED`/no phone skipped), quiet hours in configured timezone (`BLOCKED_QUIET_HOURS`), and 7-day `SENT` cap (`BLOCKED_FREQUENCY_CAP`). Creates a one-time payment link on `SENT` only. `at` override returns `403` when `ENVIRONMENT=production`. |
| `POST` | `/nudges/run` | `L2_MANAGER`, `L1_MANAGER`, `EXECUTIVE` | Body `{channel?, at?}`. Evaluates and nudges every open `DIGITAL` case in the caller's visible scope. Returns `{evaluated, sent, blocked_quiet_hours, blocked_frequency_cap, skipped, results}`. |
| `GET` | `/cases/{id}/contact-attempts` | Any authenticated (case visibility) | Lists contact attempts newest-first with readable `reason` (including blocked quiet-hours and frequency-cap messages). Raw `/pay/{token}` URLs are redacted to `/pay/[REDACTED]` for `AGENT`. |

### Public Borrower Payment Links (No Login)
| Method | Path | Auth / Roles | Description |
|--------|------|--------------|-------------|
| `GET` | `/pay/{token}` | Public | Returns `{first_name, amount_due, original_amount, amount_paid, status, payment_summary, expires_at, is_mock, demo_label}` only. No phone, email, address, or account number. Unknown, expired, used, or settled tokens all return the same generic `404` (`"Link not valid."`). |
| `POST` | `/pay/{token}/initiate` | Public | Optional body `{amount?}` (defaults to full `amount_due`; must be `> 0` and `<= amount_due`) and optional `Idempotency-Key` header. Creates/returns an `INITIATED` payment (`mode=LINK`) and mock `gateway_reference`. |
| `GET` | `/pay/{token}/payments/{payment_id}` | Public | Minimal confirmation polling snapshot for a payment initiated via `{token}` (no PII). |
| `GET` | `/pay/{token}/receipt` | Public | Returns the `MOCK RECEIPT` (receipt number, `masked_account` as `XXXX-1234`, amount, timestamp, case status) only after a payment for `{token}` is `CONFIRMED`. |

### On-Spot Payments, Mock Gateway, Webhook & Receipts
| Method | Path | Auth / Roles | Description |
|--------|------|--------------|-------------|
| `POST` | `/cases/{id}/payments` | `AGENT` only (own assigned case) | Body `{amount}` and **required** `Idempotency-Key` header (`400` if missing). Creates/returns an `INITIATED` payment (`mode=ON_SPOT`). Returns `403` for other agents/managers, `409` if key reused on another case. |
| `GET` | `/cases/{id}/payments` | Any authenticated (case visibility) | Returns `{case_id, amount_paid, amount_due, payment_summary, items}` for the case. |
| `GET` | `/payments/{id}` | Manager in scope or assigned `AGENT` | Status snapshot used for polling until `CONFIRMED` or `FAILED`. |
| `GET` | `/payments/{id}/receipt` | Manager in scope or assigned `AGENT` | Returns `MOCK RECEIPT` with masked account (`XXXX-1234`) after `CONFIRMED` (`409` before confirmation). |
| `POST` | `/mock-gateway/pay` | Public (**disabled in production** -> `404`) | Body `{gateway_reference, outcome: SUCCESS\|FAILED, amount?}`. Signs JSON with HMAC-SHA256 (`GATEWAY_WEBHOOK_SECRET`) and dispatches a real ASGI `POST /webhooks/gateway`. |
| `POST` | `/webhooks/gateway` | Signed webhook (`X-Gateway-Signature`) | Verifies HMAC-SHA256 via `hmac.compare_digest` (`401` if missing/invalid). Inside one DB transaction: ignores duplicate `CONFIRMED` events (`200`), rejects amount mismatches (`400`), sets `FAILED` without altering case, or sets `CONFIRMED` + flushes before calling `mark_case_paid_or_closed()` (full payment marks case `PAID` and open links `used_at`; partial payment keeps case open and link usable). Logs a mock receipt `ContactAttempt`. |

### Audit Events Logged (Module 6, Hash-Chained, No PII / No Raw Tokens)
- `NUDGE_SENT`, `NUDGE_BLOCKED`
- `PAYMENT_LINK_CREATED`, `PAYMENT_INITIATED`, `PAYMENT_CONFIRMED`, `PAYMENT_FAILED`
- `WEBHOOK_REJECTED`, `DUPLICATE_WEBHOOK_IGNORED`, `RECEIPT_ISSUED`

---

## Module 7: Promise-to-Pay, Broken-Promise Escalation & Disputes

> **Invariant:** No promise, escalation, or dispute action may ever mark a case `PAID` or `CLOSED`. Only a `CONFIRMED` payment does that.

Configuration defaults in `config_settings`: `promise_max_days=14`, `promise_grace_hours=24`, `promise_check_minutes=15`. Outside `ENVIRONMENT=test`, an in-process stdlib `asyncio` task runs `check_promises` every `promise_check_minutes`.

### Promises & Escalations
| Method | Path | Auth / Roles | Description |
|--------|------|--------------|-------------|
| `POST` | `/cases/{id}/promises` | `AGENT` only (own assigned cases) | Body `{promised_date, promised_amount, note?}`. Validates date is today (in configured timezone) through `today + promise_max_days`, amount `> 0` and `<= amount_due`, no active `DISPUTED` status, and only one `OPEN` promise per case (`409` otherwise). Sets case status to `PROMISE_MADE`. |
| `POST` | `/promises/{id}/cancel` | Case's assigned `AGENT` or manager in scope | Body `{reason}` (required). Sets promise `CANCELLED`, restores case from `PROMISE_MADE` to `IN_PROGRESS` (if visits exist) or `ASSIGNED`, and audits `PROMISE_CANCELLED`. |
| `POST` | `/promises/check` | `L2_MANAGER`, `L1_MANAGER`, `EXECUTIVE` | Optional body `{at?}` (`at` override disabled in production -> `403`). Evaluates all `OPEN` promises in caller scope using one idempotent DB transaction per promise. `KEPT` when confirmed payments after promise creation cover `promised_amount` (or full due by end of `promised_date + promise_grace_hours`) without marking case `PAID`. `BROKEN` after grace increments `loan_accounts.broken_promises`, appends a new `risk_scores` row, escalates to agent's L2 manager (`manager_id`, falling back to active L1 manager), reverts case to `ASSIGNED`/`IN_PROGRESS`, and sets `next_action=ESCALATED_TO_MANAGER`. |
| `GET` | `/promises` | Any authenticated (role-scoped via `get_visible_user_ids`) | Paginated promise queue. Filters: `status` (`OPEN`, `KEPT`, `BROKEN`, `CANCELLED`), `due_before`, `case_id`, `page`, `page_size`. Phones are masked. |
| `GET` | `/cases/{id}/promises` | Any authenticated (case visibility) | Lists promises for one case, newest first. |
| `GET` | `/escalations` | `L2_MANAGER`, `L1_MANAGER`, `EXECUTIVE` | Lists broken-promise cases escalated to the caller or their team, newest first (deduped by case), with reason and `next_action`. |
| `POST` | `/escalations/{case_id}/acknowledge` | `L2_MANAGER`, `L1_MANAGER`, `EXECUTIVE` (in scope) | Body `{next_action: REASSIGN\|RE-VISIT\|DIGITAL_FOLLOWUP\|LEGAL_REVIEW, note}`. Records manager action on the case without altering payment status. |

### Disputes
| Method | Path | Auth / Roles | Description |
|--------|------|--------------|-------------|
| `POST` | `/cases/{id}/disputes` | `AGENT` only (own assigned cases) | Body `{reason_code: ALREADY_PAID\|WRONG_AMOUNT\|NOT_THE_BORROWER\|HARDSHIP\|OTHER, description}`. Creates `OPEN` dispute with `owner_id` = agent's L2 manager (or active L1 fallback) and sets case `DISPUTED`. While `DISPUTED`, nudges are skipped with a stored `ContactStatus.SKIPPED` reason. |
| `GET` | `/disputes` | Any authenticated (role-scoped) | Paginated disputes queue. Filters: `status`, `case_id`, `page`, `page_size`. |
| `GET` | `/cases/{id}/disputes` | Any authenticated (case visibility) | Lists disputes for one case, newest first. |
| `POST` | `/disputes/{id}/resolve` | Dispute `owner_id` or higher manager in their tree (`AGENT` -> `403`, peer L2 -> `403`) | Body `{outcome: CONTINUE_COLLECTION\|ADJUSTMENT_REQUIRED\|WITHDRAWN, note?}` (`note` required for `ADJUSTMENT_REQUIRED`). `CONTINUE_COLLECTION` sets case `IN_PROGRESS`; `ADJUSTMENT_REQUIRED` keeps case `DISPUTED`; `WITHDRAWN` restores `ASSIGNED`/`IN_PROGRESS`. Never marks `PAID` or `CLOSED`. |

### Nudge Engine Touchpoints (Module 7)
- `DISPUTED` case: nudge skipped, stored as `ContactAttempt(status=SKIPPED)` with reason, audited as `NUDGE_BLOCKED` (`reason: case_disputed`).
- `OPEN` promise more than 1 local day away: nudge skipped with stored `SKIPPED` reason (`open_promise_before_due_date`).
- Day before `promised_date`: polite promise-reminder nudge sent through the existing engine (respects quiet hours and weekly frequency cap).

### Audit Events Logged (Module 7, Hash-Chained, No PII)
- `PROMISE_CREATED`, `PROMISE_CANCELLED`, `PROMISE_KEPT`, `PROMISE_BROKEN`, `PROMISE_ESCALATED`, `ESCALATION_ACKNOWLEDGED`
- `DISPUTE_RAISED`, `DISPUTE_RESOLVED`

---

## Module 8A: Manager Console API Additions

| Method | Path | Auth / Roles | Description |
|--------|------|--------------|-------------|
| `GET` | `/agents` | `L2_MANAGER`, `L1_MANAGER`, `EXECUTIVE` (`AGENT` -> `403`) | Returns agents in caller's visible team for reassign dropdowns (`id`, `username`, `full_name`, `pin_codes`, `is_active`, `open_cases`, `capacity`). No contact details. |
| `GET` | `/config/settings` | `L2_MANAGER`, `L1_MANAGER`, `EXECUTIVE` (`AGENT` -> `403`) | Returns whitelisted editable settings (`field_score_threshold`, `max_cases_per_agent`, `default_missed_emis`, `quiet_hours_start`, `quiet_hours_end`, `max_contacts_per_week`, `promise_max_days`, `promise_grace_hours`, `payment_link_ttl_hours`) plus `is_production`. |
| `PUT` | `/config/settings` | `L1_MANAGER`, `EXECUTIVE` only (`L2_MANAGER`/`AGENT` -> `403`) | Updates any subset of the 9 whitelisted keys with strict type/range checks (`StrictInt`, `HH:MM`, `extra="forbid"` rejects unknown keys with `422`, empty body returns `400`). Writes PII-free `CONFIG_CHANGED` audit rows (`key`, `old_value`, `new_value`). |
| `POST` | `/config/reclassify` | `L1_MANAGER`, `EXECUTIVE` only (`L2_MANAGER`/`AGENT` -> `403`) | Re-evaluates `cases.is_default` across all cases against active `default_missed_emis` and returns `{threshold, evaluated, changed, marked_default, cleared_default}`. Audited as `DEFAULTS_RECLASSIFIED`. |

### Existing Endpoint Extensions (Module 8A)
- `GET /cases`: added role-scoped search `q` (borrower name, `CASE-xxxx` ref, or masked account last-4), filters `channel` (`FIELD`/`DIGITAL`) and `risk_band` (`HIGH`/`MEDIUM`/`LOW`), whitelisted `sort_by` (`risk_score`, `dpd`, `overdue_amount`, `status`, `updated_at`) and `sort_dir` (`asc`/`desc`), and list fields `case_reference`, `masked_account`, `assigned_agent_name`, `assigned_agent_username`, `last_activity_at`.
- `GET /escalations`: added `case_reference`, `masked_account`, and audit-derived `score_before`, `score_after`, `acknowledged_by`, `acknowledged_by_name`, `acknowledged_at`.
- `GET /disputes`: added `case_reference`, `masked_account`.

### Audit Events Logged (Module 8A, Hash-Chained, No PII)
- `CONFIG_CHANGED` (`key`, `old_value`, `new_value`)
- `DEFAULTS_RECLASSIFIED` (`threshold`, `evaluated`, `changed`, `marked_default`, `cleared_default`)

---

## Module 8B: Live Shift Location, Dashboard Metrics & Agent Progress

> **Privacy & Honesty Invariants:** Location pings are accepted ONLY while an agent has an active shift (`ended_at IS NULL`). Audit rows never contain coordinates. Dashboards expose zero phone, email, street address, or account numbers, and count only `CONFIRMED` payments as collected.

### Shift & Location Endpoints
| Method | Path | Auth / Roles | Description |
|--------|------|--------------|-------------|
| `GET` | `/agent/shift/active` | `AGENT` only | Returns `{active, shift}` for restoring active shift state on reload. |
| `POST` | `/agent/shift/start` | `AGENT` only | Idempotently starts a shift (`created=false` if already active). Audited as `SHIFT_STARTED` (no coords). |
| `POST` | `/agent/shift/end` | `AGENT` only | Ends the active shift (`409` if none). Audited as `SHIFT_ENDED` (no coords). |
| `POST` | `/agent/location` | `AGENT` only | Body `{latitude, longitude, accuracy_m?}`. Returns `409` without an active shift. Rate-limited to 1 stored ping per 15s per agent (extra pings return `200` with `stored=false`). Stores server UTC `recorded_at`. |
| `GET` | `/manager/live-locations` | `L2_MANAGER`, `L1_MANAGER`, `EXECUTIVE` (`AGENT` -> `403`) | Scoped via `get_visible_user_ids`. Returns active-shift agents and their latest ping only (no history). Pings older than 10 minutes return `state: "STALE"` (`last seen N min ago`). |
| `GET` | `/manager/agents/{id}/trail?date=YYYY-MM-DD` | `L2_MANAGER`, `L1_MANAGER`, `EXECUTIVE` (`AGENT` -> `403`) | That local day's visits (with outcome, no borrower PII) and pings for one agent in scope (`404` outside scope). Audited as `LOCATION_VIEWED` (counts/date only, no coords). |

Retention: `config_settings.location_retention_days` (default `7`) drives `cleanup_old_locations()`, invoked inside the periodic lifespan task in `main.py` (logs `LOCATIONS_PRUNED` when rows are removed).

### Dashboard & Agent Progress Endpoints
| Method | Path | Auth / Roles | Description |
|--------|------|--------------|-------------|
| `GET` | `/dashboard/summary?from=&to=` | `L2_MANAGER`, `L1_MANAGER`, `EXECUTIVE` (`AGENT` -> `403`) | Filters cohort cases by `cases.created_at` date in configured timezone. Returns `total_cases`, `open_cases`, `total_overdue_amount` (intake overdue), `confirmed_collected_amount` (`CONFIRMED` payments only), `collection_rate` = `SUM(CONFIRMED payments) / SUM(intake overdue_amount) * 100` (`null` if overdue is 0), `cases_by_status`, `cases_by_channel`, `open_promises`, `broken_promises`, `open_disputes`. |
| `GET` | `/dashboard/ageing` | `L2_MANAGER`, `L1_MANAGER`, `EXECUTIVE` (`AGENT` -> `403`) | Count and overdue amount per configured DPD bucket (`dpd_buckets`), including zero-count buckets. |
| `GET` | `/dashboard/cost-per-recovery` | `L2_MANAGER`, `L1_MANAGER`, `EXECUTIVE` (`AGENT` -> `403`) | `(visits * cost_per_visit + nudges_sent * cost_per_nudge + calls * cost_per_call) / confirmed_collected`. Unit costs (`250`, `2`, `15`) are clearly labelled `ILLUSTRATIVE ASSUMPTIONS` and editable via `PUT /config/settings`. Returns `null` + `reason` when nothing is collected yet. |
| `GET` | `/dashboard/agents?sort_by=&sort_dir=` | `L2_MANAGER`, `L1_MANAGER`, `EXECUTIVE` (`AGENT` -> `403`) | REAL leaderboard of visible agents (idle agents show zeros): `open_cases`, `visits`, `calls`, `confirmed_collected`, `allocated_overdue`, `promises_kept`, `promises_broken`, `recovery_ratio`. |
| `GET` | `/dashboard/activity?limit=25` | `L2_MANAGER`, `L1_MANAGER`, `EXECUTIVE` (`AGENT` -> `403`) | Newest-first recent events (`VISIT`, `PAYMENT_CONFIRMED`, `PROMISE_BROKEN`, `ESCALATION`, `DISPUTE_RAISED`) with `borrower_first_name` and `case_reference` (`CASE-xxxx`) only. |
| `GET` | `/dashboard/map-cases` | `L2_MANAGER`, `L1_MANAGER`, `EXECUTIVE` (`AGENT` -> `403`) | Cases in scope with approximate centre `(lat, lng)` from `backend/seed/pincode_coords.csv` (`is_approximate: true`), risk band, status, and `unmapped_count`. |
| `GET` | `/dashboard/portfolio` | `L1_MANAGER`, `EXECUTIVE` only (`L2_MANAGER`/`AGENT` -> `403`) | Aggregated totals `by_city` and `by_team` (L2 manager subtrees plus Digital/Unassigned pool). |
| `GET` | `/agent/progress` | `AGENT` only | Self-only `open_cases`, visits/calls today and this week, confirmed collected (week & total), promises kept/broken, and real leaderboard `rank` / `total_agents` (`"No ranking yet"` when idle). Never returns other agents' names or amounts. |

### Adding Pin-Code Coordinates (`backend/seed/pincode_coords.csv`)
Cases never call external geocoding APIs or expose street-level coordinates. To map additional pin codes, append rows to `backend/seed/pincode_coords.csv` with columns `pin_code,city,state,lat,lng,note` using approximate postal-area centres (labelled `ILLUSTRATIVE`); `load_pincode_coords()` reloads automatically when the file mtime changes.

### Audit Events Logged (Module 8B, Hash-Chained, No Coordinates)
- `SHIFT_STARTED`, `SHIFT_ENDED`, `LOCATION_VIEWED`, `LOCATIONS_PRUNED`
- `CONFIG_CHANGED` (now also covers `cost_per_visit`, `cost_per_nudge`, `cost_per_call`)

---

## Module 9A: Masking Policy, Audited Reveal, Encryption at Rest, Audit Screen & Borrower Opt-Out

> **API Masking Invariant:** Every borrower-returning endpoint routes through `apply_masking(role, data)` (`backend/app/utils/masking.py`). All internal roles (`AGENT`, `L2_MANAGER`, `L1_MANAGER`, `EXECUTIVE`) receive masked `phone` (`98XXXXX210`), `email` (`a*****@domain`), `address` (city and pin code only), and `masked_account` (`XXXX-1234`). The raw `account_number` key is removed from **all** API responses (including `GET /cases`, `GET /cases/{id}`, `POST /cases/intake` skipped rows, `GET /disputes`, `GET /promises`, and `GET /escalations`).

| Method | Path | Auth / Roles | Description |
|--------|------|--------------|-------------|
| `POST` | `/cases/{id}/reveal-contact` | `AGENT` only (own assigned open case) | Body `{reason: CALL_BORROWER\|VERIFY_IDENTITY}`. Returns `{case_id, phone, reason, expires_in_seconds: 30}` once with `Cache-Control: no-store`. Never returns email or address. Rate-limited to 20 reveals per hour per agent (`429`). Refuses `PAID`/`CLOSED` (`409`) and other agents' cases (`403`). Audits `CONTACT_REVEALED` with IDs and reason code only (never the number). |
| `POST` | `/cases/{id}/contact-preference` | `L2_MANAGER`, `L1_MANAGER`, `EXECUTIVE` (`AGENT` -> `403`) | Body `{do_not_contact: bool, reason: string (3-255 chars)}`. Sets or clears `borrowers.do_not_contact` (`source=MANAGER`). Audits `CONTACT_PREFERENCE_CHANGED` with phone/email redacted from `reason`. |
| `POST` | `/pay/{token}/opt-out` | Public (valid, unused, unexpired token on open case) | Sets `borrowers.do_not_contact=true` (`source=BORROWER_LINK`), leaves payment link payable, audits `BORROWER_OPTED_OUT` with IDs only, and returns confirmation message. Invalid/used/expired tokens return generic `404` (`"Link not valid."`). |
| `GET` | `/audit` | `L2_MANAGER`, `L1_MANAGER`, `EXECUTIVE` (`AGENT` -> `403`) | Read-only, newest-first, paginated audit log scoped to actors in caller's visible team (`EXECUTIVE` sees all). Filters: `action`, `actor`, `actor_id`, `entity_type`, `entity_id`, `date_from`, `date_to`, `page`, `page_size`. |
| `GET` | `/audit/verify` | `L1_MANAGER`, `EXECUTIVE` only (`L2_MANAGER`/`AGENT` -> `403`) | Recomputes SHA-256 hash chain across `audit_logs` and returns `{ok, total_rows_checked, first_broken_row_id, checked_at}`. |
| `GET` | `/audit/export.csv` | `L1_MANAGER`, `EXECUTIVE` only (`L2_MANAGER`/`AGENT` -> `403`) | Same filters as `GET /audit`. Downloads CSV with formula-injection escaping and no personal data. |

There is **no** `POST`, `PUT`, `PATCH`, or `DELETE` endpoint for `/audit`.

### Updated Existing Responses (Module 9A)
- `GET /cases/{id}`: adds `contact_reveal_count` and `borrower.do_not_contact`, `borrower.do_not_contact_at`, `borrower.do_not_contact_source`. Replaces `account.account_number` with `account.masked_account`.
- `GET /pay/{token}`: adds `do_not_contact` boolean (still minimal: first name only, zero sensitive PII).
- `POST /cases/{id}/nudges` & `POST /nudges/run`: skip opted-out borrowers with stored `ContactStatus.SKIPPED` (`DO_NOT_CONTACT`) and audit `NUDGE_BLOCKED`.

### Audit Events Logged (Module 9A, Hash-Chained, No PII)
- `CONTACT_REVEALED` (`agent_id`, `case_id`, `reason`)
- `BORROWER_OPTED_OUT` (`borrower_id`, `case_id`, `payment_link_id`, `source`)
- `CONTACT_PREFERENCE_CHANGED` (`borrower_id`, `case_id`, `previous_do_not_contact`, `previous_source`, `do_not_contact`, `source`, scrubbed `reason`)
- `NUDGE_BLOCKED` (`reason_code: "DO_NOT_CONTACT"`)

---

## Module 10: Borrower Notes, Sentiment View & Multilingual Reminders

> **Privacy & Rule-Based Transparency:** `borrower_notes.text` is encrypted at rest (`EncryptedString`, `enc:v1:`). Audit rows never contain note text or matched substrings. Sentiment uses a starter lexicon (`backend/app/data/sentiment_lexicon.json`, drafted for demo, to be reviewed by native speakers before real use) and is never a verdict about a person. Nothing in Module 10 marks a case `PAID`/`CLOSED` or creates/changes a promise automatically.

| Method | Path | Auth / Roles | Description |
|--------|------|--------------|-------------|
| `POST` | `/cases/{id}/notes` | `AGENT` only (own assigned case) | Body `{text (1..2000 chars), language, source (TYPED\|VOICE), reason_code?, stated_promise_date?}`. Keeps borrower's exact wording, encrypts text at rest, scores sentiment in the same request, sets `Cache-Control: no-store`. Audits `NOTE_CAPTURED` with IDs, language, source, and sentiment label only. Allowed `reason_code`: `JOB_LOSS`, `MEDICAL`, `BUSINESS_SLOWDOWN`, `DISPUTE`, `FORGOT`, `TRAVEL`, `OTHER`. Allowed `language`: `en`, `hi`, `mr`, `bn`, `gu`, `kn`, `ml`, `or`, `pa`, `ta`, `te`, `ur`. |
| `GET` | `/cases/{id}/notes` | Assigned `AGENT` or scoped manager (`L2_MANAGER`, `L1_MANAGER`, `EXECUTIVE`) | Returns `{case_id, latest_sentiment, latest_sentiment_score, items}` newest-first with text, language, source, sentiment, score, transparent `sentiment_matches`, override history (if any), `reason_code`, `stated_promise_date`, `created_at`, and `agent_name`. Other agents and out-of-scope teams get `403`. `Cache-Control: no-store`. |
| `POST` | `/notes/{id}/sentiment-override` | `L2_MANAGER`, `L1_MANAGER`, `EXECUTIVE` in scope (`AGENT` -> `403`) | Body `{sentiment: POSITIVE\|NEUTRAL\|NEGATIVE, reason (3..500 chars)}`. Preserves `sentiment_original` / `sentiment_original_score`, stores scrubbed override reason/actor/time, and audits `NOTE_SENTIMENT_OVERRIDDEN` without note text. |
| `GET` | `/dashboard/sentiment?level=state\|city\|case&from=&to=` | `L2_MANAGER`, `L1_MANAGER`, `EXECUTIVE` (`AGENT` -> `403`) | Scoped with `get_visible_user_ids`. State/city derive strictly from `backend/seed/pincode_coords.csv` (never free text). Groups below `config_settings.sentiment_min_notes` (default `3`) suppress counts, shares, scores, mood, and coordinates and return `"Not enough notes to show (privacy minimum)"`. `mood_rule`: `POSITIVE` when `share_positive >= 0.5` and `> share_negative`; `NEGATIVE` when `share_negative >= 0.5` and `> share_positive`; `MIXED` otherwise. `level=case` returns latest label per case with first name and masked `CASE-XXXX` only (no note text). |

### Updated Existing Responses (Module 10)
- `POST /cases/{id}/nudges` and `GET /cases/{id}/contact-attempts`: now include `language` (`en`, `hi`, `mr`, or `null` for non-templated attempts such as `CALL`). Templates follow `borrowers.preferred_language` from `backend/app/data/nudge_templates.json` (fallback to `en`).
- `GET /pay/{token}`: adds `preferred_language` (`en`, `hi`, or `mr`, fallback `en`) so the public page defaults to the borrower's language. No extra personal data added.

### Config Defaults Added (Module 10)
- `sentiment_positive_threshold`: `0.25`
- `sentiment_negative_threshold`: `-0.25`
- `sentiment_min_notes`: `3`

### Audit Events Logged (Module 10, Hash-Chained, No Note Text)
- `NOTE_CAPTURED` (`note_id`, `case_id`, `agent_id`, `language`, `source`, `sentiment`)
- `NOTE_SENTIMENT_OVERRIDDEN` (`note_id`, `case_id`, `original_sentiment`, `previous_sentiment`, `new_sentiment`, scrubbed `reason`)
- `NUDGE_SENT` (now also records resolved `language`)

---

## Module 5B: Offline Sync & Idempotency (`AGENT` Only)

> **Safety Invariant:** Offline sync supports `VISIT`, `CALL`, `NOTE`, and `PROMISE` only. Payments, phone reveals, disputes, and shift location updates are never accepted offline. No offline action may mark a case `PAID` or `CLOSED`. Server UTC time remains the audit truth; `recorded_offline: true` is flagged when `server_time - captured_at > 120s` (future device timestamps never override server UTC and return `false`).

| Method | Path | Auth / Roles | Description |
|--------|------|--------------|-------------|
| `POST` | `/sync/batch` | `AGENT` only (non-agents -> `403`, missing/expired/revoked JWT -> `401`) | Body `{"actions": [{client_action_id, type: VISIT\|CALL\|NOTE\|PROMISE, case_id, payload, captured_at?}]}` (max `50` items -> `422`, max `256 KB` body -> `413`, invalid JSON / `NaN` / `Infinity` -> `400`). Each action is validated independently so one bad item never fails the batch. Reuses `record_visit`, `record_call`, `create_borrower_note`, and `create_promise`. Returns `Cache-Control: no-store` and `{total, applied, duplicate_ignored, rejected, results: [{client_action_id, type, case_id, status: APPLIED\|DUPLICATE_IGNORED\|REJECTED, entity_id, server_time, captured_at, recorded_offline, case_status, reason}]}`. |

### Idempotency on Existing Online Endpoints (Module 5B)
- `POST /cases/{id}/visits`, `POST /cases/{id}/calls`, `POST /cases/{id}/notes`, and `POST /cases/{id}/promises` now accept optional `client_action_id` (UUID, canonicalized lowercase) and `captured_at` (ISO-8601 UTC timestamp).
- Replaying the same `client_action_id` for the same agent/case returns the existing record with `duplicate: true` (`200 OK`, including `POST /cases/{id}/notes` which returns `201` on create and `200` on replay). Reusing another agent's/case's `client_action_id` returns `409` (or `REJECTED` in `/sync/batch`) with no data leak.
- Responses include `client_action_id`, `captured_at`, `recorded_offline`, and `duplicate`.
- `GET /cases/{id}/timeline` now sorts same-tick events deterministically using `TIMELINE_EVENT_PRIORITY` (`SCORE < ALLOCATION < VISIT < CALL < PROMISE < DISPUTE`) then row `id`, and includes `captured_at` and `recorded_offline` in `meta` for `VISIT`, `CALL`, and `PROMISE` entries.

### Audit Events Logged (Module 5B, Hash-Chained, Counts Only)
- `SYNC_BATCH_APPLIED` (`total`, `applied`, `duplicate_ignored`, `rejected`, `applied_by_type` — zero PII, zero note text, zero GPS coordinates)
- Normal per-action rows (`VISIT_CHECKIN`, `CALL_LOGGED`, `NOTE_CAPTURED`, `PROMISE_CREATED`) now also record boolean `recorded_offline`.

---

## Module 9B: Learning Loop, Manager Score Override, Sync Token & Hardening

> **Governance & Privacy Invariants:** Rule-weight tuning only **suggests** — no score, route, or allocation changes without explicit `L1_MANAGER` / `EXECUTIVE` approval. No ML accuracy claims. Language, state, city, pin code, and protected attributes are strictly banned from scoring inputs. Override audit rows store IDs and numeric values only (no freeform reason text, no PII). Nothing here marks a case `PAID` or `CLOSED`.

### Learning Loop & Next Actions
| Method | Path | Auth / Roles | Description |
|--------|------|--------------|-------------|
| `GET` | `/learning/outcomes` | `L2_MANAGER`, `L1_MANAGER`, `EXECUTIVE` (`AGENT` -> `403`) | Returns real confirmed outcome counts and rates (`PAID_IN_FULL`, `PARTIAL_PAID`, `PROMISE_KEPT`, `PROMISE_BROKEN`, `NO_CONTACT`, `DISPUTED`, `STILL_OPEN`) overall, by score band, and by scoring factor with sample sizes, `min_cases`, `enough_data`, and active model version/weights. |
| `POST` | `/learning/run` | `L1_MANAGER`, `EXECUTIVE` only (`L2`/`AGENT` -> `403`) | Recomputes rule-weight tuning suggestions (`±20%` cap, `[0, factor_cap]`, inward rounding) when `decided_cases >= learning_min_cases`. Replaces older `PENDING` rows for the same factor. Returns honest `"Not enough data yet"` when below minimum. Rate-limited (`30/min/user`). |
| `GET` | `/learning/suggestions` | `L2_MANAGER`, `L1_MANAGER`, `EXECUTIVE` (`AGENT` -> `403`) | Optional `?status=PENDING\|APPROVED\|REJECTED`. Returns suggestions with evidence JSON, decider metadata, and active weights/version. |
| `POST` | `/learning/suggestions/{id}/decide` | `L1_MANAGER`, `EXECUTIVE` only (`L2`/`AGENT` -> `403`) | Body `{decision: APPROVE\|REJECT, note (required, >= 3 chars), extra="forbid"}`. Re-checks bounds/active weight atomically (`409` on replay/stale). On `APPROVE`: updates `config_settings.scoring_weight_<factor>`, bumps `scoring_model_version` (`rules-v2`, ...), audits `LEARNING_WEIGHT_APPROVED`, does **not** auto-rescore. |
| `POST` | `/learning/rescore` | `L1_MANAGER`, `EXECUTIVE` only (`L2`/`AGENT` -> `403`) | Rescores open cases only using active approved weights, appends new `risk_scores` history rows, skips `PAID`/`CLOSED` cases, and returns `{model_version, rescored_count, skipped_closed_count, moved_bands_count, band_moves}` (`CASE-XXXX` only). |
| `GET` | `/cases/{id}/next-actions` | Assigned `AGENT` or manager in scope (`403` otherwise) | Computes read-only next-best-action hints from `backend/app/data/next_actions.json` with plain-language reasons and structured evidence (never echoes raw note text, never executes automatically). |

### Manager Score Override
| Method | Path | Auth / Roles | Description |
|--------|------|--------------|-------------|
| `POST` | `/cases/{id}/score-override` | `L2_MANAGER`, `L1_MANAGER`, `EXECUTIVE` in scope (`AGENT` -> `403`) | Body `{new_band: HIGH\|MEDIUM\|LOW` **or** `new_score: 0..100` (exactly one), `reason (>= 10 chars)`, `expires_in_days (1..30, default 7)`, `extra="forbid"}`. `L2_MANAGER` limited to own team and `±30` points; `PAID`/`CLOSED` return `409`. Stores row in `case_score_overrides` without altering `cases.risk_score` or `risk_scores` history. Governs queue ordering, band filtering, and routing while active. |
| `POST` | `/cases/{id}/score-override/revoke` | `L2_MANAGER`, `L1_MANAGER`, `EXECUTIVE` in scope (`AGENT` -> `403`) | Revokes active override (`404` if none, `409` on `PAID`/`CLOSED`) so computed score governs immediately. |

### Agent Sync Token & Auth Updates
- `POST /auth/login`: returns `sync_token` and `sync_expires_in` (`SYNC_TOKEN_HOURS * 3600`, default `8h`) for `AGENT` accounts only (`null` for managers/executives). `access_token` stays at `15` minutes (`token_use="access"`).
- `token_use="sync"` (`scope="sync:batch"`) is accepted **exclusively** on `POST /sync/batch` and `POST /auth/logout` (self-revocation only); it returns `401` on `/auth/refresh` and every other route.
- `POST /auth/logout`: accepts optional body `{sync_token}` to revoke both the caller's access token and own sync token (cross-user sync revocation ignored). Also accepts caller's `sync_token` as Bearer if `access_token` already expired.

### Config, Rate Limiting & Security Headers
- `GET/PUT /config/settings`: added `learning_min_cases` (`5..500`, default `20`) and `learning_retention_days` (`30..3650`, default `365`). `scoring_weight_*` and `scoring_model_version` are intentionally excluded from `PUT /config/settings` (`422`).
- Rate limiting: `POST /auth/login` (`LOGIN_RATE_LIMIT_PER_MINUTE`, default `20/min/IP`), `POST /auth/refresh`, `/pay/{token}/*`, `/learning/*` write routes, and override endpoints return `429` with `Retry-After`. Proxy headers are ignored unless `TRUST_PROXY_HEADERS=true` (reads right-to-left using `TRUSTED_PROXY_COUNT`).
- Security headers on all API responses: `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, and `Cache-Control: no-store` on authenticated JSON prefixes (including `/learning`).

### Audit Events Logged (Module 9B, Hash-Chained, No PII)
- `LEARNING_RUN` (`enough_data`, `decided_cases`, `min_cases`, `created_count`, `superseded_count`, `model_version`)
- `LEARNING_WEIGHT_APPROVED` (`suggestion_id`, `factor`, `old_weight`, `new_weight`, `old_model_version`, `new_model_version`)
- `LEARNING_WEIGHT_REJECTED` (`suggestion_id`, `factor`, `current_weight`, `proposed_weight`)
- `CASES_RESCORED` (`model_version`, `rescored_count`, `skipped_closed_count`, `moved_bands_count`)
- `SCORE_OVERRIDDEN`, `SCORE_OVERRIDE_REVOKED`, `SCORE_OVERRIDE_EXPIRED` (IDs and numeric scores/delta/days **only** — no reason text)
- `LEARNING_RECORDS_PRUNED` (counts only)

---

## Module P: Deployment, Health Probes & Organisation Scoping

| Method | Path | Auth / Roles | Description |
|--------|------|--------------|-------------|
| `GET` | `/health` | Public | Fast liveness probe (`{"status": "ok"}`, no DB call). |
| `GET` | `/ready` | Public | Readiness probe checking PostgreSQL/SQLite connectivity (`SELECT 1`) and optional Redis health (`200` when ready, `503` otherwise). |

### Organisation Fields & Filters (Alembic `0002_add_org_fields`)
- Optional CSV columns on `POST /cases/intake`: `branch` (`<= 80`), `region` (`<= 80`), `portfolio_code` (`<= 64`). Existing 16-column CSVs continue to work unchanged.
- `GET /cases`, `GET /dashboard/summary`, and `GET /dashboard/ageing`: accept optional query params `branch`, `region`, and `portfolio_code`.
- When `branch` and/or `region` are configured on an `L1_MANAGER` or `L2_MANAGER` user, queries and `GET /cases/{id}` enforce strict scoping to matching cases (`403` outside scope). `EXECUTIVE` sees all branches/regions.
- `GET /cases` items and `GET /cases/{id}` include `branch`, `region`, and `portfolio_code`.
- Full machine-readable specification: [docs/openapi.json](openapi.json) (`python scripts/export_openapi.py`).

### Audit Events Logged (Module P, CLI Scripts)
- `USER_CREATED` (`username`, `role`, `branch`, `region`, `pin_code_count` — never password)
- `DEMO_USER_DISABLED` (`username`, `role`)

---

## Module R: Suggested Visit Route (Straight-Line Haversine Only)

> **Honesty rule:** Distances are straight-line (haversine) between approximate pin-code centres (`backend/seed/pincode_coords.csv`), NOT road routing or traffic aware. Results are deterministic suggestions only and never modify assignments or statuses. See [docs/route-planning.md](route-planning.md).

| Method | Path | Auth / Roles | Description |
|--------|------|--------------|-------------|
| `GET` | `/agent/route-plan` | `AGENT` only (`403` for non-agents) | Returns the logged-in agent's suggested stop order for eligible open `FIELD` cases (excludes `PAID`, `CLOSED`, `DISPUTED`, and `OPEN` promises due strictly after local today), start point (`ACTIVE_SHIFT_PING` if fresh else `ASSIGNED_PIN_CODE` else `NONE`), `location_unknown` list for unmapped pin codes, straight-line totals comparison (`current_order_total_km`, `suggested_total_km`, `difference_km`), visit-window warning, and active weights. First name only; masked via `apply_masking()`. |
| `GET` | `/manager/agents/{agent_id}/route-plan` | `L2_MANAGER`, `L1_MANAGER`, `EXECUTIVE` (`AGENT` -> `403`, out-of-scope or non-agent -> `404`) | Returns the same plan for one agent in scope for manager review. Audits `ROUTE_PLAN_VIEWED` with IDs and counts only (zero coordinates or PII). |

### Config Defaults Added (Module R)
Editable via `PUT /config/settings` (`L1_MANAGER`/`EXECUTIVE` only):
- `route_max_stops`: `StrictInt`, `1..100` (default `25`)
- `route_risk_weight`: `Decimal`, `0..10` (default `1.00`)
- `route_distance_weight`: `Decimal`, `0..10` (default `1.00`)

### Audit Events Logged (Module R, Hash-Chained, No Coords or PII)
- `ROUTE_PLAN_VIEWED` (`agent_id`, `stop_count`, `unknown_count`, `truncated_count`, `start_source`, `outside_visit_window`)
