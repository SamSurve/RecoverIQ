# RecoverIQ

**One case. One trail. Full visibility.**

RecoverIQ is an AI-powered fintech debt-collections platform for banks and NBFCs (QUASAR 5.0 hackathon, Team OBSEDIAN SQUAD).

## Tech Stack
- **Backend:** Python FastAPI, SQLAlchemy, SQLite for demo (PostgreSQL-ready)
- **Frontend:** Mobile-first Progressive Web App (PWA)
- **Auth & Compliance:** JWT (4 roles: Agent, L2 Manager, L1 Manager, Executive; borrower uses a secure one-time payment link with no login), hash-chained audit log, role-based masking, quiet hours (8 PM to 8 AM)

## Languages

RecoverIQ supports **English (`en`)**, **Hindi (`hi`, हिन्दी)**, and **Marathi (`mr`, मराठी)** across the login page, agent mobile app, manager console, and borrower payment page (`/pay/:token`).

> **Important:** All Hindi and Marathi interface translations (and the starter sentiment lexicon) are **AI-drafted for demo purposes only** and **must be reviewed by a native speaker and legal/compliance team before real use**.

See [docs/i18n.md](docs/i18n.md) and [docs/i18n-glossary.md](docs/i18n-glossary.md) for architecture details, key-parity checks (`npm --prefix frontend run i18n:check`), and the terminology glossary.

## Setup & Run

When `DATABASE_URL` is unset, RecoverIQ defaults to the absolute SQLite path `backend/recoveriq.db` (resolved relative to the codebase, so commands work identically from any working directory).

1. Copy `.env.example` to `.env` and set a strong `SECRET_KEY` (16+ chars) and optional `DEMO_SEED_PASSWORD`.
2. Create a Python virtual environment and install `backend/requirements.txt`:
   ```bash
   python -m venv .venv
   pip install -r backend/requirements.txt
   ```
3. Initialize the database and seed the DEMO-ONLY staff users (from the project root):
   ```bash
   python backend/init_db.py
   python backend/seed/seed_users.py
   ```
4. Run the FastAPI server (from the project root, or from `backend/` without `--app-dir backend`):
   ```bash
   uvicorn app.main:app --app-dir backend --reload
   ```
   Open interactive API docs at `http://127.0.0.1:8000/docs`.
5. Run all backend tests from the project root:
   ```bash
   python -m pytest backend/tests -v
   ```

See [docs/SKILLS.md](docs/SKILLS.md) for the agent skills used as references during development.

## Run the frontend (Windows PowerShell)

1. Copy `frontend/.env.example` to `frontend/.env` and set `VITE_API_BASE_URL` (plus `VITE_ENABLE_DEMO_LOGIN=true` and `VITE_DEMO_PASSWORD` for dev-only demo login buttons).
2. Install dependencies and start the Vite dev server (port `5173`):
   ```powershell
   cd frontend
   npm install
   npm run dev
   ```
3. Keep the backend running in a second PowerShell window from the project root:
   ```powershell
   uvicorn app.main:app --app-dir backend --reload
   ```
4. Open `http://localhost:5173` on your laptop (or resize DevTools to `390px` width for the mobile agent view).
5. **Demo login not working?** If the dev-only demo login buttons return HTTP `401`, make sure `VITE_DEMO_PASSWORD` in `frontend/.env` matches `DEMO_SEED_PASSWORD` in your root `.env` (never commit real passwords). Re-run `python backend/seed/seed_users.py` if you changed the seed password on a fresh database (note: existing users keep their hashed password until updated/re-seeded), then restart the frontend (`npm run dev`).
6. **Open from a phone on the same Wi-Fi:**
   - Find your PC's Wi-Fi IPv4 address (`ipconfig`), e.g. `192.168.1.42`.
   - In root `.env`, add that origin to `CORS_ORIGINS`:
     ```env
     CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173,http://192.168.1.42:5173
     ```
   - In `frontend/.env`, set `VITE_API_BASE_URL=http://192.168.1.42:8000` (note: mobile browsers restrict `navigator.geolocation` on plain HTTP non-localhost origins, so GPS works on `localhost` or over HTTPS).
   - Start both servers bound to `0.0.0.0`:
     ```powershell
     uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port 8000 --reload
     cd frontend; npm run dev -- --host
     ```
   - Open `http://192.168.1.42:5173` on the phone.

## Payments (mock)

RecoverIQ uses **MOCK** providers for WhatsApp, SMS, email nudges, and payment gateway confirmation (no real messages or money move).

- Set `GATEWAY_WEBHOOK_SECRET` (16+ random chars) and `ENVIRONMENT=development` in `.env` (production refuses to start without `GATEWAY_WEBHOOK_SECRET` and disables both `at` nudge overrides and `POST /mock-gateway/pay`).
- Every payment starts as `INITIATED` with an `Idempotency-Key` and moves to `CONFIRMED` (or `FAILED`) **only** after `POST /webhooks/gateway` verifies the HMAC-SHA256 `X-Gateway-Signature` header.
- Borrowers pay via the no-login public route `http://localhost:5173/pay/{token}` created when a nudge is sent; agents collect on-spot payments from the case detail screen.
- See [docs/demo-script.md](docs/demo-script.md) for the step-by-step **Case B (Sneha)** and **Case A (Ramesh)** demos.

## Promises and escalation

Agents record one `OPEN` promise-to-pay per assigned case (`POST /cases/{id}/promises`, default max 14 days, up to amount still due) and can cancel it with a reason before recording another. A `KEPT` promise never marks a case `PAID` or `CLOSED` — only a gateway-confirmed payment does.

- An in-process `asyncio` task runs `check_promises` every `promise_check_minutes` (default `15`) outside `ENVIRONMENT=test`; managers can also run `POST /promises/check` (with optional `at` timestamp outside production).
- If a promise stays uncovered past the end of `promised_date` plus `promise_grace_hours` (default `24`), it transitions idempotently to `BROKEN`, increments `loan_accounts.broken_promises`, appends a new `risk_scores` entry, escalates to the agent's L2 manager (or active L1 fallback), sets `next_action=ESCALATED_TO_MANAGER`, and writes hash-chained audit logs.
- Agents can also raise disputes (`POST /cases/{id}/disputes`) which pause digital nudges until resolved by the owning manager or a higher manager (`POST /disputes/{id}/resolve`). See `Case A: Ramesh, the broken promise` in [docs/demo-script.md](docs/demo-script.md).

## Manager app

L2 Managers, L1 Managers, and Executives have a laptop-first operations console (1280px default, tablet-safe at 1024px) at `http://localhost:5173/cases` so every manager workflow runs without Swagger (`/docs`). Agents are blocked by role guards on both the API (`403`) and UI routes.

- **Cases** (`/cases`): ranked table with search (`q` by borrower name or masked case reference), filters, sortable headers, pagination, and a slide-over drawer showing masked borrower data, risk reasons, score history, promises, contact history, and merged timeline.
- **Intake** (`/intake`): drag-and-drop CSV upload (`.csv`, max 5 MB), optional `auto_route` toggle, result summary, sample column guide, and downloadable skipped-rows CSV.
- **Allocation** (`/allocation`): confirmed **Run allocation** and **Send nudges now** actions (double-submit guarded; dev-only `at` override excluded from production builds), workload bars against capacity, unassigned queue, reassign dialog (`GET /agents`), and allocation history.
- **Escalations** (`/escalations`) and **Disputes** (`/disputes`): acknowledge broken-promise escalations with next action/note (persists who and when) and resolve disputes with an explicit reminder that resolving never marks a case `PAID` or `CLOSED`.
- **Settings** (`/settings`): grouped configuration forms with inline validation and **Reclassify defaults** confirmation (read-only for `L2_MANAGER`; writable by `L1_MANAGER` and `EXECUTIVE`). See [docs/qa-manager.md](docs/qa-manager.md) and the **Manager flow without Swagger** section of [docs/demo-script.md](docs/demo-script.md).

## Dashboards and live map

- **Overview** (`/overview`, new manager landing page): real KPI tiles (only `CONFIRMED` payments count), transparent **Cost per recovery** formula using illustrative unit-cost defaults (`cost_per_visit`, `cost_per_nudge`, `cost_per_call`), plain SVG DPD ageing chart with data table fallback, status/channel breakdowns, masked recent activity feed, **Team comparison** (`L1_MANAGER`/`EXECUTIVE`), and **Portfolio by city** (`EXECUTIVE`).
- **Live map** (`/map`) & **Agent trail** (`/map/trail`): Leaflet with OpenStreetMap tiles (attribution visible), `LIVE` vs `STALE` (>10 min) agent markers, shape+text risk-band case pins from `backend/seed/pincode_coords.csv` (no street-level geocoding), layer toggles, 15s auto-refresh with pause, and per-day visit/ping trail.
- **Agents leaderboard** (`/agents`) & **My progress** (`/agent/progress`): real rankings sorted by confirmed collections (idle agents show zero); agents see only their own stats and rank/total.
- **Privacy note:** Field agent location is tracked **only while a shift is active** (`Start shift` / `End shift` on mobile home), pauses when the tab is hidden, and stops on End shift, logout, and idle logout. Managers see only agents inside their visible team, coordinates are **never** written to `audit_logs`, and pings are pruned after `location_retention_days` (default `7` days).
- **Demo seed (non-production only):** `python backend/seed/demo_activity.py` (add `--cleanup` to remove). See [docs/qa-dashboard.md](docs/qa-dashboard.md) and the **Live map and dashboards** section of [docs/demo-script.md](docs/demo-script.md).

## Security and privacy

Controls implemented today (see [docs/security.md](docs/security.md) for details and explicit limitations):
- **API-level role masking:** A single `apply_masking(role, data)` policy masks `phone` (`98XXXXX210`), `email` (`a*****@domain`), and `address` (city + pin code only), and removes raw `account_number` from all API responses (`masked_account` and `case_reference` only).
- **Audited phone reveal:** Assigned field agents can reveal a borrower's full phone number on an open case via `POST /cases/{id}/reveal-contact` (`CALL_BORROWER` / `VERIFY_IDENTITY`, 20/hour limit, `Cache-Control: no-store`, 30-second memory-only display with `tel:` link, audited without storing the number).
- **Encryption at rest:** `borrowers.phone`, `email`, and `address` are encrypted with `Fernet` / `MultiFernet` (`cryptography`) using keys from `.env` (`FIELD_ENCRYPTION_KEY`, `BLIND_INDEX_KEY`), with an indexed `HMAC-SHA256` `phone_hash` blind index for intake deduplication and an idempotent migration (`python backend/migrate_encrypt_pii.py`). `full_name`, `city`, `state`, `pin_code`, and `loan_accounts.account_number` remain plaintext by design for search/routing/uniqueness.
- **Read-only audit trail:** Hash-chained `audit_logs` screen at `/audit` (`GET /audit`, `/audit/verify`, `/audit/export.csv`) with no write/edit/delete endpoints, plus `python scripts/tamper_demo.py` to demonstrate tamper detection on a temporary DB copy.
- **Borrower opt-out:** One-click **Stop reminder messages** on `/pay/:token` (`POST /pay/{token}/opt-out`) pauses digital reminders (`SKIPPED` / `DO_NOT_CONTACT`) without cancelling the debt or blocking payment; managers can set/clear with a reason (`POST /cases/{id}/contact-preference`).

## Voice notes and sentiment

- **Agent note capture (`en`, `hi`, `mr`):** Assigned field agents capture typed or browser-dictated (`SpeechRecognition`) borrower notes on `/agent/cases/:id` with optional reason codes and informational stated promise dates. Audio is **never** recorded or stored — Chrome/Edge may use the browser vendor's speech service (requires internet); browsers without support fall back cleanly to typing. Note text is encrypted at rest (`enc:v1:`) and never written to audit details or logs.
- **Transparent rule-based sentiment & map:** `backend/app/data/sentiment_lexicon.json` scores notes (`POSITIVE` / `NEUTRAL` / `NEGATIVE`) with negation handling (starter lexicon drafted for demo, to be reviewed by native speakers before real use; not a verdict about a person). Managers view `/sentiment` (**State**, **City**, **Case**) using pin-code CSV coordinates and shape+text mood bubbles; groups under `sentiment_min_notes` (default `3`) are hidden. Managers can override labels with an audited reason while keeping the original rule label.
- **Multilingual reminders & payment page:** Digital nudge and receipt templates (`backend/app/data/nudge_templates.json`) follow `borrowers.preferred_language` (`en`, `hi`, `mr`; unknown falls back to `en`; Hindi/Marathi drafted for demo pending native-speaker review). `/pay/:token` includes an `English | हिन्दी | मराठी` switch defaulting to the borrower's preferred language.
- **Demo seed (non-production only):** `python backend/seed/demo_notes.py` (add `--cleanup` to remove). See [docs/qa-voice.md](docs/qa-voice.md) and **Voice note and sentiment** in [docs/demo-script.md](docs/demo-script.md).

## Offline mode (agent app)

- **App shell & cached data:** Production builds (`npm --prefix frontend run build` + `npx vite preview --host localhost --port 5173`) register a small hand-written service worker (`frontend/public/sw.js`) that caches only static app-shell assets (never API responses) so `/agent` opens offline. Opened cases and the worklist are cached in IndexedDB with masked data only (no revealed phone numbers, tokens, passwords, or other agents' notes).
- **Offline actions & safe sync:** Agents can record **visits (with captured GPS)**, **calls**, **typed notes**, and **promises** offline; each gets a UUID `client_action_id` and `captured_at`, shows immediately as **Waiting to sync**, and syncs idempotently via `POST /sync/batch` when signal returns (duplicates return `DUPLICATE_IGNORED`, invalid/stale actions return `REJECTED` with a reason and stay visible until dismissed). **Payments, phone reveal, raising disputes, starting shift live location, and voice dictation are disabled offline** (`Needs a connection`).
- **Privacy & logout:** Logout (with a warning modal if unsynced items exist) and 15-minute idle auto-logout clear the entire IndexedDB cache and outbox. See [docs/qa-offline.md](docs/qa-offline.md) for the Chrome DevTools walkthrough.

## Learning loop

- **Rule-weight tuning from outcomes (no auto-changes):** `/learning` compares confirmed outcomes (`PAID_IN_FULL`, `PARTIAL_PAID`, `PROMISE_KEPT`, `PROMISE_BROKEN`, `NO_CONTACT`, `DISPUTED`, `STILL_OPEN`) across score bands and scoring factors. Below `learning_min_cases` (default `20`), it honestly shows **Not enough data yet**. Suggestions stay capped at `±20%` and never change weights, routes, or scores until an `L1_MANAGER` or `EXECUTIVE` approves with a note. No black-box model or accuracy claims are made.
- **Fairness rule & next-best actions:** Scoring inputs exclude `language`, `preferred_language`, `state`, `city`, `pin_code`, and protected attributes. Editable hints in `backend/app/data/next_actions.json` appear read-only on case views with plain-language reasons and trigger no automation.
- **Manager score overrides & demo seed:** Managers can temporarily override queue priority (`case_score_overrides`, L2 `±30` own-team limit, expiry/revoke) without altering computed `risk_scores` history or `PAID`/`CLOSED` cases. Run `python backend/seed/demo_outcomes.py` (non-production only; `--cleanup` to remove) to populate 26 sample outcome cases. See [docs/learning.md](docs/learning.md) and [docs/qa-learning.md](docs/qa-learning.md).

## Demo 50-case CSV generator

Generate a reproducible 50-case fictional CSV (including Ramesh Patil and Sneha Kulkarni plus 48 accounts across 5 states and 11 cities using only illustrative pin codes from `backend/seed/pincode_coords.csv`):

```powershell
python backend/seed/generate_demo_csv.py --count 50 --seed 42 --out backend/seed/demo_cases_50.csv
```

Add `--with-errors N` to append deliberately invalid rows (bad pin code, negative amount, missing phone) for testing skipped-row reporting, or `--force` to overwrite an existing file. It writes a CSV only and does not modify your database. See **Generate 50-case demo CSV** in [docs/demo-script.md](docs/demo-script.md).

## Run with Docker

RecoverIQ ships with a multi-service Docker Compose stack (`postgres`, `redis`, `app`, `worker`, `frontend`):

1. Copy `.env.example` to `.env` and fill unique generated secrets (see the commands inside `.env.example` and [docs/BANK_ONBOARDING.md](docs/BANK_ONBOARDING.md)).
2. Optional for local evaluation with demo users and 50 fictional cases: copy `docker-compose.override.example.yml` to `docker-compose.override.yml` (sets `ENVIRONMENT=development` and `SEED_DEMO_DATA=true`, which is refused in `production`).
3. Build and start:
   ```powershell
   docker compose up --build -d
   ```
4. Verify health and open the app:
   - UI: `http://localhost:8080`
   - Health / readiness: `http://localhost:8080/api/health` and `http://localhost:8080/api/ready`
   - Smoke test: `python scripts/smoke_test.py --base-url http://localhost:8080/api`
5. Stop cleanly (keep data volumes):
   ```powershell
   docker compose down
   ```

See [docs/BANK_ONBOARDING.md](docs/BANK_ONBOARDING.md) for bank IT setup, backups, key rotation, CSV intake, webhook integration, and honest production-readiness gaps, and [docs/load-test.md](docs/load-test.md) for measured laptop load-test results.
