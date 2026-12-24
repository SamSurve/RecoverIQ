# Decisions Log (Module 11 — Unattended Mode)

This file records design notes and safety-first choices made during Module 11 unattended execution.

## 2026-12-21 — Pre-check: Module P state
- **Finding:** `git status` is clean and `origin/main` is already at `f400826 docs(deploy): add bank onboarding kit, load test report, deployment QA, and screenshots`. All 8 Module P commits are already committed and pushed.
- **Decision:** Skip redoing Module P commits and proceed directly with Module 11, while still executing the complete dual-database pytest suite (SQLite + PostgreSQL) and clean Docker smoke test during Module 11 Section 4.

## 2026-12-21 — Module 11 Design Note
- **Scope:** Demo day pack (`docs/demo/`), safe one-command demo reset & two checkpoint scripts (`scripts/demo_reset.py`, `scripts/demo_reset.ps1`, `scripts/demo_step_ramesh_break_promise.py`, `scripts/demo_step_sneha_nudge.py`), repository polish (`README.md`, `docs/README.md`, `CREDITS.md`, `docs/SKILLS.md`), and final quality pass (dual-DB pytest, Vitest, `i18n:check`, Vite build, Hallmark `sloplint.mjs`, browser QA at `390px`/`1024px`/`1280px` in `en`/`hi`/`mr`, repo hygiene audit, clean Docker smoke test, `docs/FINAL_REPORT.md`).
- **No new features, no new packages, no schema changes, no new API endpoints.** UI changes occur only if browser QA exposes a blocker or major bug (with Hallmark design rules + `sloplint.mjs` after).

## 2026-12-21 — Safety decisions for `scripts/demo_reset.py` and checkpoint scripts
- **Explicit target required:** `demo_reset.py`, `demo_step_ramesh_break_promise.py`, and `demo_step_sneha_nudge.py` require `--target <sqlite-path>` or `--database-url <url>` (never default to `backend/recoveriq.db`).
- **PostgreSQL schema guard:** `--schema` is validated strictly against `^[a-z_][a-z0-9_]{0,62}$` and refuses system schemas including `public`, `pg_catalog`, `information_schema`, and `pg_toast` so a reset can never drop a bank's `public` schema.
- **Atomic rebuild & backup-first on `--force`:** For SQLite, existing non-empty targets are rejected without `--force`; with `--force`, an online SQLite backup is created first (`--backup-dir`, defaulting to alongside the target file), then the fresh DB is built in a temp sibling file and atomically replaced via `os.replace()`. For PostgreSQL, existing populated schemas require `--force` and a successful `pg_dump --schema=<name>` backup before `DROP SCHEMA ... CASCADE`.
- **No secrets printed:** Login table prints usernames, roles, names, and pin codes only, referencing `DEMO_SEED_PASSWORD` without printing any password, token, or encryption key.
- **Non-production guard:** Refuses `ENVIRONMENT=production`/`prod` (or `APP_ENV`) from either process environment or `.env` (read via `dotenv_values`, never printed).

## 2026-12-21 — Checkpoint scripts database targeting
- `scripts/demo_step_ramesh_break_promise.py` and `scripts/demo_step_sneha_nudge.py` also require explicit `--target` or `--database-url` (with optional `--schema`) so presenters cannot accidentally mutate a real database during rehearsal.

## 2026-12-21 — Skills doc location
- `CREDITS.md` lives at repository root and `SKILLS.md` lives at `docs/SKILLS.md` (existing location linked by `README.md` and `CREDITS.md`). Both are updated in place without creating a duplicate root `SKILLS.md`.

## 2026-12-21 — Honest status for submitted deck comparisons
- The submitted hackathon deck file is not stored in the repository (only `reference/skills/` exists inside `reference/`). `docs/demo/TECH_TRUTH_SHEET.md` and `docs/demo/PS_TRACEABILITY.md` therefore compare the deck claims explicitly listed in the task brief (React Native, Node/Express, Google Maps, trained ML model, real gateway/SMS/WhatsApp) and the QUASAR Fintech requirements against the real codebase, noting honestly that the original deck PDF/PPTX is not in the repo to verify any additional slides.

## 2026-12-21 — QA bug triage & disposable test isolation
- **Browser QA method:** Executed headless Chrome via existing `puppeteer-core` against a throwaway SQLite demo DB (`demo_reset.py`) and a throwaway Vite production build (`--outDir` in scratch) without touching `.env`, `frontend/.env`, `frontend/dist`, or `backend/recoveriq.db`.
- **Fixed immediately (blockers/major UI):** (1) `PayPage.jsx` now syncs `document.documentElement.lang` with the active borrower language (`mr`/`hi`/`en`) so Devanagari line-height CSS applies; (2) `EscalationsPage.jsx` + `manager.css` compact table spacing fixes the clipped `Acknowledge` button and narrow `Reason` column at `1280px`; (3) `AgentsPage.jsx` + `manager.css` compact header wrapping fixes the clipped `Recovery ratio` column at `1280px`.
- **Deferred as minor (`docs/KNOWN_ISSUES.md`):** `1024px` scroll-wrapped `History` button on `AllocationPage`, zoomed-out map marker overlap, sub-rupee `₹0` rounding on `Cost per recovery`, `CASE-0029` line wrap at `1024px`, 5 residual English dynamic strings in `hi`/`mr` mode (including inner `ReceiptBox` labels), transient parallel jsdom timing in `CaseDetailPromisesDisputes.test.jsx`, and pre-existing `sloplint`/Vite/Starlette/Alembic warnings.
- **Clean Docker verification:** Used an isolated project name (`recoveriq-m11-qa`), temporary env file with random secrets in scratch, and `FRONTEND_PORT=18088`, then tore everything down (`down -v --remove-orphans`) and deleted the temporary env file.

## 2026-12-25 — Module R Design Note (Suggested Visit Route)
- **Scope:** Small Module R only — deterministic suggested visit ordering for an agent's open `FIELD` cases (suggestion only, never automatic assignment or visit scheduling). Zero new packages.
- **Honesty boundary:** Uses straight-line (haversine, `R = 6371.0088 km`) distance between illustrative pin-code centre points (`backend/seed/pincode_coords.csv`). Not road routing, not traffic aware, and no fuel/time/cost savings claims anywhere — only factual old-order vs suggested-order straight-line km for the same cases.
- **Backend changes:**
  - `config_settings` defaults (no DB schema migration): `route_max_stops=25`, `route_risk_weight=1.0`, `route_distance_weight=1.0` (editable by `L1_MANAGER` / `EXECUTIVE` via `PUT /config/settings`; `L2_MANAGER` read-only).
  - `backend/app/services/routing_plan.py`: `haversine_km()`, active-shift fresh ping (`<= STALE_AFTER_MINUTES`) else first assigned mapped pin-code centre, excludes `PAID`/`CLOSED`/`DISPUTED` and future `OPEN` promises (`promised_date > local_today`), warns when outside allowed visit window (`quiet_hours_end`–`quiet_hours_start` in configured timezone) while still returning the plan, caps stops at `route_max_stops`, runs priority-weighted nearest neighbour + 2-opt improvement under a `1.0s` monotonic time cap, lists missing pin codes separately in `location_unknown`, sums rounded leg distances so totals match displayed legs identically.
  - Endpoints: `GET /agent/route-plan` (`AGENT` only, own open `FIELD` cases) and `GET /manager/agents/{agent_id}/route-plan` (`L2`/`L1`/`EXECUTIVE` in scope, `404` out of scope, audits `ROUTE_PLAN_VIEWED` with IDs and counts only — no coordinates or borrower PII). Note: `AGENT` callers hitting `/manager/*` receive `403` consistently with `GET /manager/agents/{id}/trail`, while out-of-scope managers and non-agent IDs receive `404`.
- **Frontend changes (Hallmark Cobalt daylight tokens, `en`/`hi`/`mr` exact key parity):**
  - Agent navigation choice: keep the 4-tab bottom nav uncrowded at `390px` (especially for Hindi/Marathi labels) and add a prominent **"Today's route"** action link on `AgentHomePage` routing to `/agent/route`.
  - Reuse `LeafletMap.jsx` with optional `routeStops` (numbered `1..N` markers + polyline) and `routeStart` (`S` marker).
  - Reuse existing IndexedDB `meta` store (`route_plan:<owner_user_id>`, sanitized with no phone/email/address/account_number) so no IndexedDB version bump is needed; cleared on logout, idle logout, user switch, and `401` cache wipe.
  - Manager view: add **Trail** | **Route** tabs inside `AgentTrailPage.jsx` (`/map/trail?tab=route`) sharing the agent selector and Leaflet map.
  - Settings: add "Route suggestions" group in `SettingsPage.jsx` (`route_max_stops`, `route_risk_weight`, `route_distance_weight`).

## 2026-12-25 — Payment-Link TTL Test Clock-Drift Fix
- **Why:** Running the full backend suite on `2026-12-25` exposed 5 failures in 4 older tests (`test_encryption_at_rest.py`, `test_multilingual_nudges.py`, `test_nudges_payments.py`, `test_opt_out.py`) that hardcoded `"at": "2026-12-19T10:00:00+05:30"` with a 72-hour payment-link TTL (`expires_at = 2026-12-22`), returning `404` on `/pay/{token}` once real time passed `2026-12-22`.
- **Choice:** Replace only those hardcoded test timestamps with dynamic today `10:00`/`11:00` `Asia/Kolkata` timestamps; leave production nudge and TTL logic unchanged.

## 2026-12-25 — Merge Remote `README.md` (`c629a76`)
- **Why:** `origin/main` advanced with a user-authored concise `README.md` rewrite (`c629a76`).
- **Choice:** Perform a standard merge (no rebase or force push), preserve the concise remote `README.md`, and add one honest sentence on straight-line suggested visit routes plus the `docs/route-planning.md` link.
