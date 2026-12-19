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
- [ ] Module 5: agent screens
- [ ] Module 6: nudges + payments
- [ ] Module 7: promise-to-pay + escalation
- [ ] Module 8: dashboards
- [ ] Module 9: audit + security + masking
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

## Known issues / TODO
- No UI, agent visit/call logging, nudges, or payments routes yet (scheduled for Modules 5-11).
- Starlette emits a deprecation warning for `httpx` in `TestClient` (`httpx2` suggested); harmless for demo.
- Note: `sample_cases.csv` uses fixed demo dates relative to 2026-12-19 (`2026-08-21` = 120d ago for Ramesh, `2026-11-04` = 45d ago for Sneha); Module 11 will generate the 50-case dataset dynamically.

## Last session summary
- Module 4 complete: fixed default SQLite path to absolute `backend/recoveriq.db` (cwd-independent), added routing config defaults (`field_score_threshold`, `max_cases_per_agent`, `dpd_buckets`), added `services/routing.py`, `services/allocation.py`, `schemas/allocation.py`, `routers/allocation.py` (`POST /allocation/run`, `POST /cases/{id}/reassign`, `GET /allocation/workload`, `GET /allocation/unassigned`, `GET /cases/{id}/allocations`, `GET/PUT /config/routing`), added optional `?auto_route=true` on `POST /cases/intake`, added `agent3` to `seed_users.py`, added `tests/test_routing_allocation.py`, and updated docs/tests.
- Test results (`python -m pytest backend/tests -v`): **29 passed, 1 warning in 81.72s** across Modules 1-4 (`test_schema.py` 10/10, `test_auth.py` 7/7, `test_intake_scoring.py` 6/6, `test_routing_allocation.py` 6/6).
- Next: Module 5 (agent screens).