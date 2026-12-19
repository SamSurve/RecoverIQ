# PROJECT_CONTEXT.md (living memory. Update after every module)

## Project
RecoverIQ: AI-powered debt collections platform for banks and NBFCs.
Event: QUASAR 5.0 hackathon, Fintech problem statement.
Team: OBSEDIAN SQUAD, Thakur Shyamnarayan Engineering College.
Goal: a working, demonstrable prototype. One case. One trail. Full visibility.

## What we are building (plain words)
Banks have overdue loans. The app loads the overdue accounts, gives each a risk score with reasons, sends risky ones to field agents and safe ones to digital nudges (WhatsApp/SMS payment links), tracks every payment and promise, and shows managers a live dashboard with a full audit trail.

## Roles (login required)
1. Agent: phone-size screens. Own worklist, case history, GPS check-in, voice note, payment capture.
2. L2 Manager: own team, reassign cases, broken-promise escalations.
3. L1 Manager: larger area, many L2 managers and teams.
4. Executive: whole-company dashboard (collection rate, ageing, cost per recovery).
Demo logins: agent1, l2manager, l1manager, exec (plus demo-login buttons on the login page).
Borrower: no login. Secure one-time payment link only.

## Tier 1 features (all required)
1 Case intake via CSV, one case per account, no duplicates
2 Risk score 0-100 with reasons, ranked queue
3 Channel decision (high risk -> field, low risk -> digital)
4 Allocation by pin code + DPD bucket, reassign, workload balance
5 Agent app: worklist, case history, call and visit log
6 GPS + time check-in
7 Digital nudges with payment link, frequency caps, quiet hours
8 Payments: paid ONLY after gateway confirmation, idempotency, instant receipt
9 Promise-to-pay, broken promise auto-flag and escalation, dispute routing
10 Role-based dashboards
11 Offline mode with safe sync
12 Audit log of every action
13 RBAC + masked data
14 Default classification, configurable rule (e.g. 3+ missed EMIs)
15 Voice borrower notes (Hindi, Marathi, English) with timestamp
16 City and state sentiment view

## Tier 2 extras
Hash-chained audit log, explainable score with manager override and learning loop, fair-practice guard, config panel, real leaderboard, REST APIs + webhooks.

## Demo cases (seed 50 cases including these)
Case A: Ramesh Patil, Pune 411030, Rs 48,000, DPD 92, 3 missed EMIs, 1 broken promise, score about 87, field route. GPS check-in, Marathi voice note, promise taken, promise breaks, auto-escalates to L2 manager.
Case B: Sneha Kulkarni, Nashik 422001, Rs 6,500, DPD 12, first miss, score about 22, digital route. WhatsApp link at 10 AM, a 9 PM nudge is blocked by quiet hours, she pays, gateway confirms, case closes, receipt sent.

## Tech stack
FastAPI + SQLAlchemy + SQLite (PostgreSQL-ready), mobile-first PWA website, JWT auth, mock gateway/SMS/WhatsApp.

## Module plan and status
- [x] Module 0: project structure
- [x] Module 1: database schema
- [x] Module 2: auth + roles + login/logout
- [x] Module 3: case intake + risk scoring
- [x] Module 4: allocation + routing
- [x] Module 5: agent screens
- [ ] Module 5B: offline sync
- [x] Module 6: nudges + payments
- [x] Module 7: promise-to-pay + escalation
- [x] Module 8A: manager web app (laptop layout, no charts or live map)
- [x] Module 8B: dashboards, live shift location, field map, leaderboard, and agent progress
- [ ] Module 9: audit screen, learning loop and override, opt-out, retention, encryption at rest
- [ ] Module 10: voice notes + sentiment
- [ ] Module 11: seed data + demo script
- [ ] Module 12: testing checklist

## Decisions made
- Website (PWA), not a native app. Native wrapper is on the roadmap only.
- Skills used: mattpocock-skills, gstack, hallmark (all present in `reference/skills/`); elephant-goldfish-model skipped while absent (still writing short design notes before coding per `RULES.md`).
- Not used: appwrite, agent-memory tools. This file is the memory.
- Module 1 DB schema: SQLAlchemy 2.x with `native_enum=False` (`validate_strings=True`) and `UTCDateTime` decorator for SQLite/PostgreSQL portability; SQLite enables `PRAGMA foreign_keys=ON` per connection.
- Settlement invariant: `mark_case_paid_or_closed()` enforces that a `Case` can transition to `PAID` or `CLOSED` only if a `CONFIRMED` payment exists for that case.
- `config_settings` defaults (`quiet_hours_start=20:00`, `quiet_hours_end=08:00`, `max_contacts_per_week=3`, `default_missed_emis=3`) are inserted idempotently by `init_db()`.
- Module 2 auth & security: installed `PyJWT` (replaced `python-jose` in `backend/requirements.txt`); password hashing uses stdlib `hashlib.pbkdf2_hmac` (`pbkdf2_sha256`, 600k iterations, random salt, constant-time `hmac.compare_digest`) to avoid `passlib`/`bcrypt` conflicts.
- JWT revocation uses a persistent `revoked_tokens` table (`jti` UNIQUE, `expires_at`, `revoked_at`) so logout survives restarts.
- Idle timeout (15 min) is enforced via short JWT TTL capped at `min(ACCESS_TOKEN_EXPIRE_MINUTES, IDLE_TIMEOUT_MINUTES)` and extended via `POST /auth/refresh`.
- `SECRET_KEY` and auth settings load from `.env` via `pydantic-settings` (never hardcoded); local gitignored `.env` generated with a random 64-hex `SECRET_KEY`.
- Module 3 schema update: `cases.channel` changed to nullable (`default=None`) so new cases stay unrouted until Module 4.
- Module 3 scoring: rule-based `SCORING_WEIGHTS` (`rules-v1`) totaling 100 pts (DPD 35, missed EMIs 20, overdue 15, broken promises 15, days since last payment 15); scores clamp to 0-100 and append to `risk_scores` without overwriting history. Bands: `HIGH` (60+), `MEDIUM` (35-59), `LOW` (<35).
- Module 3 intake dedup: duplicate `account_number` rows never create a second `Case`; they update the loan account, re-score the case, and increment both `updated` and `duplicates_blocked`. Audit logs record counts/IDs/scores only with no PII.
- Module 4 DB path fix: `DEFAULT_DATABASE_URL` in `app/core/config.py` (reused by `app/core/database.py`) resolves to the absolute path `backend/recoveriq.db` independent of cwd; `.env.example` and local `.env` leave `DATABASE_URL` commented out by default.
- Module 4 routing & config: added idempotent `config_settings` defaults (`field_score_threshold=50`, `max_cases_per_agent=25`, `dpd_buckets=1-30,31-60,61-90,90+`). `risk_score >= field_score_threshold` routes to `FIELD`, else `DIGITAL` (unassigned, status `NEW`). `get_dpd_bucket()` supports configurable `lo-hi` and `lo+` bands.
- Module 4 allocation & reassignment: `POST /allocation/run` processes `NEW` unrouted cases in `risk_score DESC` order and selects active visible pin-matching agents by `(open_workload, -performance_score, agent.id)` with neutral `0.5` performance when no history exists. Unassigned reasons (`NO_AGENT_FOR_PIN`, `AGENTS_AT_CAPACITY`, `READY_FOR_ALLOCATION`) are computed live with no schema change. `POST /cases/{id}/reassign` enforces RBAC, team visibility, and capacity (`409` if full) and appends immutable `allocations` rows.
- Module 4 seed: added `agent3` under `l2manager` covering Mumbai (`400001`, `400050`, `400068`) and Nagpur (`440001`, `440010`) so all pin codes in `sample_cases.csv` have field coverage.
- Module 5 backend & CORS: added `CORS_ORIGINS` (default `http://localhost:5173,http://127.0.0.1:5173`), `POST /cases/{id}/visits` (GPS -90..90 / -180..180, server UTC, moves `ASSIGNED` -> `IN_PROGRESS` on first visit), `POST /cases/{id}/calls` (`ContactAttempt` with `channel=CALL`), `GET /cases/{id}/timeline` (chronological merge of scores, allocations, visits, calls), and `GET /agent/summary`. Audited `VISIT_CHECKIN` and `CALL_LOGGED` with no PII or freeform notes.
- Module 5 frontend stack: installed Node.js LTS (`v26.15.1`) and minimal packages (`react`, `react-dom`, `react-router-dom`, `vite`, `@vitejs/plugin-react`, `vitest`, `@testing-library/react`, `@testing-library/jest-dom`, `jsdom`) with zero vulnerabilities. Chose plain CSS with OKLCH tokens (Cobalt daylight adaptation from `reference/skills/hallmark/hallmark-main`) instead of Tailwind for direct Hallmark token-stamp compliance and zero extra styling deps.
- Module 5 session & PWA: token lives in `sessionStorage`, refreshes every 10 min while active via `POST /auth/refresh`, and auto-logs out after 15 min idle. Demo-login buttons require `DEV` mode + `VITE_ENABLE_DEMO_LOGIN=true` + `VITE_DEMO_PASSWORD` (no password hardcoded in UI). Added `manifest.webmanifest` and original geometric icons; no API-caching service worker yet (scheduled for Module 5B).
- Step 0 fixes (before Module 6): `GET /cases` tie-breaks equal `risk_score` by `dpd DESC, overdue_amount DESC, id ASC`; `AGENT` responses in `GET /cases/{id}` mask `email` (`a*****@domain`) and `address` (city + pin code only); managers keep the fuller view until Module 9.
- Module 6 config & DB: added `ENVIRONMENT` alias (falls back to `APP_ENV`), `GATEWAY_WEBHOOK_SECRET` (required 16+ chars in production; never hardcoded), `PUBLIC_APP_URL`, CORS `Idempotency-Key` header, idempotent `config_settings` defaults (`timezone=Asia/Kolkata`, `nudge_channels_order=WHATSAPP,SMS,EMAIL`, `payment_link_ttl_hours=72`), and nullable `payments.payment_link_id` (upgraded idempotently by `init_db()`).
- Module 6 nudges: `NudgeProvider` interface with clearly labelled `MOCK` WhatsApp/SMS/Email providers (`backend/app/services/nudges.py`) and one fair-practice template file (`backend/app/services/nudge_templates.py`). Quiet hours evaluate in configured timezone (`zoneinfo.ZoneInfo("Asia/Kolkata")`); weekly cap counts all `SENT` attempts in trailing 7 days; `at` override disabled in production (`403`).
- Module 6 payments & webhooks: derived `amount_paid`/`amount_due` = `SUM(CONFIRMED payments)` against `loan_accounts.overdue_amount` (keeps Module 4 performance scoring and CSV re-intake safe). `POST /mock-gateway/pay` (disabled in production -> `404`) sends an HMAC-SHA256 signed ASGI `POST /webhooks/gateway` so the real verification, idempotency, mismatch rejection, partial-payment handling, `mark_case_paid_or_closed()`, open-link `used_at`, mock receipt `ContactAttempt`, and hash-chained audit paths all execute atomically in one transaction.
- Module 6 frontend: added standalone no-login `/pay/:token` (`PayPage.jsx`, no app chrome, visible demo label, all states), plus on-spot **Collect payment** (with `Idempotency-Key`, double-submit guard, status polling, `ReceiptBox`) and **Contact history** on `CaseDetailPage.jsx`.
- Module 7 schema & broken-promise count: added `PromiseStatus.CANCELLED`, `ContactStatus.SKIPPED`, `DisputeReasonCode`/`DisputeOutcome`/`EscalationAction`, `loan_accounts.broken_promises` (default `0`, preserved on CSV re-intake via `max(stored, csv, db_broken)` so Ramesh's CSV `1` rises to `2` on break and never resets downward), `cases.next_action`/`next_action_note`, promise/dispute metadata columns, and config defaults (`promise_max_days=14`, `promise_grace_hours=24`, `promise_check_minutes=15`). All columns upgrade idempotently in `init_db()`.
- Module 7 promises, escalation & scheduler: `backend/app/services/promises.py` runs one DB transaction per promise with atomic conditional `UPDATE ... WHERE status='OPEN'` for idempotency. `KEPT` never marks a case `PAID`/`CLOSED`; `BROKEN` increments `broken_promises`, appends a new `risk_scores` row via `scoring.py`, sets `escalated_to` (agent's L2 `manager_id`, falling back to active L1), reverts status to `ASSIGNED`/`IN_PROGRESS` with `next_action=ESCALATED_TO_MANAGER`, and writes PII-free `PROMISE_BROKEN`/`PROMISE_ESCALATED` audit rows. Periodic checks run in-process via stdlib `asyncio` in `lifespan` when `ENVIRONMENT != "test"` (zero new packages). Non-prod `at` override enabled on `POST /promises/check` (`403` in production).
- Module 7 disputes & nudge touchpoints: `backend/app/services/disputes.py` assigns disputes to L2 (or L1 fallback) and restricts resolution to owner or higher manager in their tree (`CONTINUE_COLLECTION`, `ADJUSTMENT_REQUIRED`, `WITHDRAWN`; never `PAID`/`CLOSED`). `nudges.py` skips `DISPUTED` cases and `OPEN` promises more than 1 local day away with stored `ContactStatus.SKIPPED` reasons, and sends a fair-practice reminder on the day before `promised_date` respecting quiet hours and caps. `GET /cases/{id}/timeline` merges `PROMISE` and `DISPUTE` events.
- Module 7 frontend (agent case detail only): `PromiseSection.jsx`, `DisputeSection.jsx`, icon + text status chips (`StatusChip`, `EscalationChip`, `PromiseStatusChip`, `DisputeStatusChip`), inline cancel confirmation, and `Escalated` chip on worklist cards.
- Module 8A backend additions: `GET /agents` (team agents with open/capacity counts, no contact details), whitelisted `GET/PUT /config/settings` (9 keys, `StrictInt`, `HH:MM`, `extra="forbid"`, `is_production` flag, L2 read-only, L1/EXEC write, PII-free `CONFIG_CHANGED` audit), `POST /config/reclassify` (`DEFAULTS_RECLASSIFIED` audit, explicit trigger after changing `default_missed_emis`). `GET /cases` adds role-scoped `q` search, `channel`/`risk_band` filters, whitelisted sorting, `case_reference`, `masked_account`, `assigned_agent_name`, and batched `last_activity_at` (existing `account_number` API field kept until Module 9 for Module 3 test compatibility). `GET /escalations` enriches items from `AuditLog` with `score_before`, `score_after`, `acknowledged_by`, `acknowledged_at`; `GET /disputes` adds `case_reference` and `masked_account`.
- Module 8A manager web app (laptop layout, zero new packages, no charts/live map): replaced `ComingSoonPage.jsx` with `ManagerLayout.jsx` (1280px sidebar + top bar, compact at 1024px, `/dashboard` redirects to `/cases`), `IdleWarningModal.jsx` (1-min warning + "Stay signed in"), `ApiErrorState.jsx` with Retry, `ModalDialog.jsx`, defensive masking helpers (`utils/masking.js`), and pages `CasesPage` + `CaseDrawer`, `IntakePage`, `AllocationPage` + `ReassignDialog` + `AllocationHistoryDialog` (dev-only `at` override stripped from production build via `import.meta.env.DEV`), `EscalationsPage`, `DisputesPage` (explicit non-Paid reminder), and `SettingsPage` (inline validation, L2 read-only, reclassify confirmation).
- Module 8B dashboards, live shift location & map: added `agent_shifts` + `agent_locations` (`models/tracking.py`, 18 tables total), `location_retention_days=7` + illustrative unit-cost defaults (`cost_per_visit=250`, `cost_per_nudge=2`, `cost_per_call=15`, editable in Settings by L1/EXEC), `backend/seed/pincode_coords.csv` (no external geocoding), `routers/location.py` (`409` off-shift, 15s rate limit `stored=false`, `LIVE` vs `STALE` >10 min, `404` out-of-scope trail, `cleanup_old_locations()` in lifespan task, zero coords in audit), `services/metrics.py` + `routers/dashboard.py` (CONFIRMED-only collection rate, transparent cost formula returning `null` at zero collected, real leaderboard including zero-activity agents, first-name+ref activity feed, portfolio for L1/EXEC, self-only `/agent/progress`), `backend/seed/demo_activity.py` (refuses prod, `--cleanup`). Approved new package: **`leaflet`** only (plain wrapper, no `react-leaflet`); charts are plain SVG + data table fallback.

## Known issues / TODO
- No offline sync / service worker caching (Module 5B) or audit screen/learning loop/override/opt-out/retention/encryption at rest (Module 9) yet.
- Mobile browsers require HTTPS (or `localhost`) for `navigator.geolocation`; testing on a phone over plain HTTP Wi-Fi shows a clear fallback error until served over HTTPS.
- Vite emits a chunk-size advisory (>500 kB) on `dist/assets/index-*.js` after bundling Leaflet; functional build succeeds with 0 errors (route code-splitting can trim this in a later polish pass).
- Render tier (`--render`) of Hallmark `sloplint.mjs` was not run because `puppeteer-core` is not installed.
- Starlette emits a deprecation warning for `httpx` in `TestClient` (`httpx2` suggested); harmless for demo.
- Note: `sample_cases.csv` uses fixed demo dates relative to 2026-12-19 (`2026-08-21` = 120d ago for Ramesh, `2026-11-04` = 45d ago for Sneha); Module 11 will generate the 50-case dataset dynamically.
- Note: Existing Module 3 API test still checks manager `email`/`address` and list `account_number` fields on raw API payloads; the Manager UI strictly masks all phone, email, address, and account numbers via `utils/masking.js` until Module 9 hardens API-level masking.

## Last session summary
- Module 8B complete: shift-gated live location tracking (`agent_shifts`, `agent_locations`, 15s rate limit, 10-min STALE detection, 7-day retention, zero-coord audits), real dashboard metrics (`summary`, `ageing`, `cost-per-recovery`, `agents` leaderboard, masked `activity`, pin-code `map-cases`, L1/EXEC `portfolio`, self-only `/agent/progress`), `pincode_coords.csv`, `demo_activity.py`, Overview (new landing route `/overview`, plain SVG charts), Live map (`leaflet` + OpenStreetMap), Agent trail, Agents leaderboard, Agent shift bar + 30s visibility-gated sender, and Agent `My progress` screen.
- Test & build results: Backend `python -m pytest backend/tests -v` -> **56 passed, 1 warning**; Frontend `npm --prefix frontend test` -> **10 files, 34 passed (34)**; `npm --prefix frontend run build` -> **built in 273ms** (0 errors, Vite chunk-size advisory for Leaflet bundle); Hallmark `sloplint.mjs --scope app` -> **0 FAIL, 6 WARN across 50 files**.
- Next: Module 9 (audit screen, learning loop and override, opt-out, retention, encryption at rest) or Module 5B (offline sync).