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
- [x] Module 5B: offline sync
- [x] Module 6: nudges + payments
- [x] Module 7: promise-to-pay + escalation
- [x] Module 8A: manager web app (laptop layout, no charts or live map)
- [x] Module 8B: dashboards, live shift location, field map, leaderboard, and agent progress
- [x] Module 9A: API masking policy, audited phone reveal, encryption at rest, audit screen + tamper demo, borrower opt-out
- [ ] Module 9B: learning loop, score override, retention anonymization, global rate limiting / hardening
- [x] Module 10: voice notes + sentiment + multilingual reminders
- [ ] Deployment and scale module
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
- Module 9A security & privacy:
  - Smoke-test fixes (`docs/qa-report.md`): `pluralize()` across manager/agent count labels, ascending risk draw order + `zIndexOffset` on `LeafletMap`, and `CaseDrawer` derives `Broken promises` from `detail.reasons` so the two can never disagree.
  - Central masking (`backend/app/utils/masking.py`): `apply_masking(role, data)` masks phone, email, address (city+pin) identically for all internal roles and removes raw `account_number` from all API responses (`test_masking_policy.py` scans every borrower endpoint for every role; `test_intake_scoring.py` and `test_routing_allocation.py` updated to assert on `id`/`masked_account`). `mask_phone()` made idempotent.
  - Audited phone reveal: `POST /cases/{id}/reveal-contact` (`AGENT` only, own open case, 20/hr/agent limit via `AuditLog` query, `Cache-Control: no-store`, `CONTACT_REVEALED` audit without phone, zero PII in logs). Agent UI reveals for 30s with `tel:` link in React state only (no storage/URL); manager drawer displays `"Contact revealed N times"`.
  - Encryption at rest: approved package **`cryptography>=42.0,<47.0`** (`46.0.7` installed). `Fernet` / `MultiFernet` via `EncryptedString` (`enc:v1:` prefix) on `borrowers.phone`, `email`, `address` + indexed `borrowers.phone_hash` (`HMAC-SHA256`, synced via SQLAlchemy `before_insert`/`before_update` events for intake dedup). Dev keys live in local gitignored `.env` only; production refuses startup without them and all envs reject placeholders. Backup `backend/recoveriq.pre-9a.db` preserved (plaintext); `backend/recoveriq.db` migrated cleanly (12/12 encrypted & hashed, idempotent `migrate_encrypt_pii.py` with `--dry-run` and `--rotate`).
  - Audit trail screen & tamper demo: `backend/app/routers/audit.py` exposes read-only `GET /audit` (L2/L1/EXEC, team-scoped), `GET /audit/verify` and `GET /audit/export.csv` (L1/EXEC only); zero write/edit/delete audit endpoints exist. Added `AuditPage.jsx` (`/audit`) and `scripts/tamper_demo.py` (temporary DB copy, refuses prod).
  - Borrower opt-out: added `do_not_contact`, `do_not_contact_at`, `do_not_contact_source` (`BORROWER_LINK` | `MANAGER`) via idempotent `init_db()` upgrade. `POST /pay/{token}/opt-out` stops digital nudges (`SKIPPED` / `DO_NOT_CONTACT`) while leaving debt, payment link usability, and field visits intact. `POST /cases/{id}/contact-preference` allows managers to set/clear with scrubbed-reason audit (`AGENT` -> `403`).
- Module 10 voice notes, sentiment & multilingual reminders (zero new packages):
  - Schema upgrades (idempotent in `init_db()`): encrypted `borrower_notes.text` (`EncryptedString`, `enc:v1:`), added `reason_code`, `stated_promise_date` (informational only), `sentiment_score`, `sentiment_matches`, `sentiment_original`, `sentiment_original_score`, `sentiment_override_reason`, `sentiment_overridden_by`, `sentiment_overridden_at`, and nullable `contact_attempts.language`; added config defaults `sentiment_positive_threshold=0.25`, `sentiment_negative_threshold=-0.25`, `sentiment_min_notes=3`.
  - Sentiment engine (`backend/app/data/sentiment_lexicon.json` + `backend/app/services/sentiment.py`): transparent rule-based scoring for English, Hindi (Devanagari + Roman), and Marathi (Devanagari + Roman) with Unicode Devanagari-safe tokenization, longest-first phrases, clause splitting, intensifiers, and SOV-aware negation. Marked as starter lexicon drafted for demo pending native-speaker review.
  - Notes & sentiment view (`routers/notes.py`, `services/sentiment_view.py`, `routers/dashboard.py`): `POST /cases/{id}/notes` (AGENT own case, verbatim text, no auto-promise, `NOTE_CAPTURED` audit without note text), `GET /cases/{id}/notes` (scoped), `POST /notes/{id}/sentiment-override` (managers in scope, preserves original value, audited), and `GET /dashboard/sentiment?level=state|city|case&from=&to=` (pin-code CSV only, privacy floor suppresses groups `< sentiment_min_notes`).
  - Multilingual templates & UI (`data/nudge_templates.json`, `data/payTranslations.js`): `en`, `hi`, `mr` templates (fallback `en`; Hindi/Marathi drafted for demo pending native-speaker review) with `STOP` opt-out and fair-practice tone; `PayPage` adds instant `English | हिन्दी | मराठी` switch (no re-fetch) defaulting to `preferred_language`; `BorrowerNoteSection` uses browser `SpeechRecognition` with editable transcript and no audio storage; `SentimentPage` + `SentimentMap` render shape+text Leaflet bubbles; system Devanagari font fallbacks avoid external font downloads.
  - Demo seed (`backend/seed/demo_notes.py`, idempotent, refuses production, `--cleanup`): added out-of-state pin codes (`560001`/`560034` Bengaluru KA, `380001`/`380009` Ahmedabad GJ) and seeded 18 sample notes + 5 `DEMO-M10-*` intake accounts (Gujarat and Nagpur intentionally `< 3` notes to show privacy suppression).
- Module 5B offline capability & safe sync (zero new packages):
  - Backend schema & migration: added nullable unique `client_action_id` (`VARCHAR(64)`, unique index via `CREATE UNIQUE INDEX IF NOT EXISTS` in `init_db()` so SQLite `ALTER TABLE` stays portable) and nullable `captured_at` (`UTCDateTime`) on `visits`, `contact_attempts`, `borrower_notes`, and `promises`. Shared helpers live in `backend/app/utils/offline.py` (`is_recorded_offline` flags records >120s behind server UTC; future clocks return `False`).
  - Idempotency & `POST /sync/batch`: online `visits`, `calls`, `notes`, and `promises` routes/services accept optional `client_action_id` + `captured_at` with `IntegrityError` rollback/re-query and return `duplicate`/`recorded_offline` (`POST /cases/{id}/notes` returns `200` on replay, `201` on create). `POST /sync/batch` (`AGENT` only, max 50 items, 256 KB body limit, strict JSON rejecting `NaN`/`Infinity`, per-item validation) reuses the existing services, blocks `PAYMENT`/`DISPUTE`/extra keys, prevents cross-agent UUID probes, never marks cases `PAID`/`CLOSED`, and audits counts-only `SYNC_BATCH_APPLIED`. Fixed flaky same-tick ordering in `get_case_timeline()` with `TIMELINE_EVENT_PRIORITY`.
  - Frontend offline layer: hand-written production-only `frontend/public/sw.js` (app shell only, Vite `writeBundle` precache injection, zero API caching), `src/offline/privacy.js` (masking, stripping tokens/passwords/revealed phone/`account_number`, filtering notes to `note.agent_id === user.id`), `src/offline/idb.js` (`worklist`, `cases`, `outbox`, `sync_log`), `src/offline/syncEngine.js` (backoff `2s..60s`, confirm-before-delete transaction, 401 pauses sync preserving outbox while clearing borrower caches), `OfflineContext.jsx`, offline-aware `AuthContext.jsx` (keeps session on `status === 0`, clears all 4 stores on logout/idle/user switch).
  - UI & QA fixes: `SyncStatusChip` (header, icon + text), `OfflineBanner`, `SyncPage` (`/agent/sync`), `LogoutConfirmModal`, `IdleWarningModal` unsynced note, disabled offline payments/phone reveal/disputes/start-shift/voice (`Needs a connection`), and immediate `Waiting to sync` display. Fixed 3 bugs found in Chrome QA (`07c`-`07f`): duplicate offline notice in Visit/Call panels, missing `ScrollToTop` on navigation, and sync notice tone / rejected reminder on manual sync.

## Known issues / TODO
- Remaining modules: **9B** (learning loop, score override, retention anonymization, global rate limiting / hardening), **deployment and scale module**, **11** (seed data + demo script), and **12** (testing checklist).
- Mobile browsers require HTTPS (or `localhost`) for `navigator.geolocation`; testing on a phone over plain HTTP Wi-Fi shows a clear fallback error until served over HTTPS.
- Vite emits a chunk-size advisory (>500 kB) on `dist/assets/index-*.js` after bundling Leaflet; functional build succeeds with 0 errors (route code-splitting can trim this in a later polish pass).
- Render tier (`--render`) of Hallmark `sloplint.mjs` was not run during this pass (static `--scope app` sweep passed with 0 FAIL, 2 WARN).
- Starlette emits a deprecation warning for `httpx` in `TestClient` (`httpx2` suggested); harmless for demo.
- Note: `sample_cases.csv` uses fixed demo dates relative to 2026-12-19 (`2026-08-21` = 120d ago for Ramesh, `2026-11-04` = 45d ago for Sneha); Module 11 will generate the 50-case dataset dynamically.
- Note: Plaintext columns `full_name`, `city`, `state`, `pin_code`, and `loan_accounts.account_number` remain unencrypted by design for search/routing/uniqueness (documented honestly in `docs/security.md`).

## Last session summary
- Module 5B complete (zero new packages): idempotent DB upgrade adding nullable unique `client_action_id` and nullable `captured_at` to `visits`, `contact_attempts`, `borrower_notes`, and `promises`; online idempotency + `recorded_offline` (>120s behind server UTC, server UTC stays audit truth); `POST /sync/batch` (`AGENT` only, max 50 items, 256 KB cap, per-item validation, reuses existing services, counts-only `SYNC_BATCH_APPLIED` audit); deterministic `TIMELINE_EVENT_PRIORITY` sorting fixing flaky `test_agent_actions.py`; production-only app-shell service worker (`dist/sw.js` with Vite precache injection, zero API caching); hand-written IndexedDB cache/outbox with strict privacy sanitizer (masked only, own notes only, wiped on logout/idle/user switch); `SyncStatusChip`, `OfflineBanner`, `LogoutConfirmModal`, `SyncPage` (`/agent/sync`), offline-disabled restricted actions, `ScrollToTop`, and `docs/qa-offline.md`. Fixed 3 visual bugs caught in live Chrome QA (`390px` & `1280px`).
- Test, build & lint results: Backend `pytest -q` -> **110 passed, 1 warning** (incl. legacy migration, duplicate/replay, mixed batch, cross-agent probe, adversarial malformed/NaN/>50/>256KB/role/token, 5-thread concurrent duplicate, and same-tick timeline tests); Frontend `vitest run` -> **16 files, 56 passed (56)**; `npm --prefix frontend run build` -> **built in 224ms** (0 errors, Leaflet chunk-size advisory); Hallmark `sloplint.mjs frontend/src --scope app` -> **0 FAIL, 5 WARN, 3 DISMISSED across 66 files**.
- Remaining: Module 9B (learning loop, score override, retention anonymization, global rate limiting), deployment and scale module, Module 11 (seed data + demo script), and Module 12 (testing checklist).