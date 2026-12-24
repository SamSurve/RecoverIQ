# RecoverIQ

**One case. One trail. Full visibility.**

RecoverIQ is a fintech debt-collections web platform built for banks and NBFCs (QUASAR 5.0 hackathon, **Team OBSEDIAN SQUAD**, Thakur Shyamnarayan Engineering College). It loads overdue loan accounts into one shared case record, scores each account `0`–`100` with human-readable reasons, routes high-risk accounts to field agents on a phone-first PWA and low-risk accounts to compliant digital reminders, tracks promises and payments, and records every action in a read-only SHA-256 hash-chained audit trail.

## What Works Today (6-Line Summary)
1. **Single-case CSV intake & explainable scoring:** Blocks duplicate accounts, neutralizes formula prefixes in CSV exports, scores `0`–`100` with `rules-v1` reasons, and routes `FIELD` vs `DIGITAL` with workload-balanced pin-code allocation.
2. **Phone-first agent PWA (with offline sync):** `390px` worklist, GPS shift check-in, call logs, browser voice/typed notes (`en`/`hi`/`mr`, no audio stored), audited 30-second phone reveal, and IndexedDB outbox synced idempotently via `POST /sync/batch`.
3. **Compliant digital nudges & strict settlement:** Quiet hours (`20:00`–`08:00` IST), 7-day frequency caps, one-click borrower opt-out, no-login `/pay/:token` link, and `PAID` status set **only** after HMAC-SHA256 webhook confirmation with idempotency keys.
4. **Promises, escalations & disputes:** Single open promise per case, atomic broken-promise detection with append-only score increase and L2 escalation, manager acknowledgement, and dispute routing that pauses nudges.
5. **Manager console, maps & governance:** `1280px` console with real KPIs (confirmed payments only), DPD ageing chart + table, live shift map, pin-code sentiment map (privacy floor `< 3` notes), real leaderboard, human-reviewed `±20%` rule-weight tuning, and score overrides.
6. **Production-structured security & deployment:** `Fernet` field encryption at rest, `HMAC-SHA256` blind index, identical role masking, read-only hash-chained audit trail with PostgreSQL advisory locks, `en`/`hi`/`mr` UI (`1,214` keys, exact parity), and 5-service non-root Docker Compose stack.

## Mock vs Real (Honest Status)

| Component | Status | Detail |
| --- | --- | --- |
| Backend API, RBAC, masking, encryption, audit chain | **Real** | FastAPI + SQLAlchemy + Alembic + PyJWT + PBKDF2-SHA256 + `cryptography` Fernet/MultiFernet + SHA-256 hash chain |
| Database, locks, rate limits & deployment | **Real** | SQLite (demo) and PostgreSQL 16 + Redis 7 + Nginx + dedicated worker via `docker-compose.yml` |
| Offline sync, promise checks & webhook verifier | **Real** | Production app-shell SW, masked IndexedDB, UUID idempotency, atomic conditional updates, HMAC-SHA256 signature verification |
| Payment gateway checkout | **Mock** | `POST /mock-gateway/pay` (disabled in production) fires signed test webhooks into the real `POST /webhooks/gateway` handler — no real money moves |
| WhatsApp, SMS & Email delivery | **Mock** | `NudgeProvider` mock implementations persist `contact_attempts` rows; quiet hours, caps, opt-out, and templates execute for real |
| Borrower / loan data & unit costs | **Illustrative** | Fictional CSV (`demo_cases_50.csv`), pin-code centroids (`pincode_coords.csv`), and editable unit-cost assumptions (`₹250`/`₹2`/`₹15`) |
| Hindi & Marathi text + sentiment lexicon | **Draft** | AI-drafted for demo (`hi.json`, `mr.json`, `nudge_templates.json`, `sentiment_lexicon.json`); must be reviewed by native speakers and legal before real use |

## Quick Start

### Option A: One-command local demo (without Docker)
1. Copy `.env.example` to `.env` and set strong unique values for `SECRET_KEY`, `GATEWAY_WEBHOOK_SECRET`, `FIELD_ENCRYPTION_KEY`, `BLIND_INDEX_KEY`, and `DEMO_SEED_PASSWORD` (see generation commands in `.env.example`).
2. Copy `frontend/.env.example` to `frontend/.env`, set `VITE_API_BASE_URL=http://127.0.0.1:8000` (and for dev-only quick-login buttons, set `VITE_ENABLE_DEMO_LOGIN=true` and `VITE_DEMO_PASSWORD` matching `DEMO_SEED_PASSWORD`).
3. Install dependencies and build a **clean isolated demo database** (never touches `backend/recoveriq.db`):
   ```powershell
   python -m venv .venv
   pip install -r backend/requirements.txt
   npm --prefix frontend install
   python scripts/demo_reset.py --target demo\stage_demo.db
   ```
4. Start backend and frontend in two terminals:
   ```powershell
   # Terminal 1 (PowerShell)
   $env:DATABASE_URL = "sqlite:///demo/stage_demo.db"
   $env:ENVIRONMENT = "development"
   uvicorn app.main:app --app-dir backend --reload

   # Terminal 2
   npm --prefix frontend run dev
   ```
   Open `http://localhost:5173` (`390px` DevTools for agent, `1280px` for manager). API docs: `http://127.0.0.1:8000/docs`.

> **Demo login tip:** If dev-only quick-login buttons return HTTP `401`, check that `VITE_DEMO_PASSWORD` in `frontend/.env` matches `DEMO_SEED_PASSWORD` in root `.env`, then restart Vite. For offline-mode testing (service worker), run `npm --prefix frontend run build` and `npx --prefix frontend vite preview --host localhost --port 5173`.

### Option B: Full stack with Docker Compose (PostgreSQL + Redis + Worker + Nginx)
1. Copy `.env.example` to `.env` with unique generated secrets.
2. *(Optional local evaluation with demo data)* Copy `docker-compose.override.example.yml` to `docker-compose.override.yml` (`ENVIRONMENT=development`, `SEED_DEMO_DATA=true`; refused in `production`).
3. Build and start:
   ```powershell
   docker compose up --build -d
   ```
4. Open `http://localhost:8080`, check `http://localhost:8080/api/health` and `http://localhost:8080/api/ready`, and verify with:
   ```powershell
   python scripts/smoke_test.py --base-url http://localhost:8080/api
   ```
5. Stop cleanly (preserving volumes):
   ```powershell
   docker compose down
   ```

## Demo Day Pack & Documentation

| Document | Purpose |
| --- | --- |
| [Demo Script — 3 Min](docs/demo/DEMO_SCRIPT_3MIN.md) | Minute-by-minute stage script with exact clicks and failure recovery |
| [Demo Script — 7 Min](docs/demo/DEMO_SCRIPT_7MIN.md) | Extended flow adding audit tamper demo, offline mode, language switch, and learning loop |
| [Judge Q&A Sheet](docs/demo/QA_SHEET.md) | 29 honest, code-grounded judge questions and answers |
| [PS Traceability Matrix](docs/demo/PS_TRACEABILITY.md) | Maps every QUASAR Fintech requirement to feature, API/screen, test, and screenshot |
| [Tech Truth Sheet](docs/demo/TECH_TRUTH_SHEET.md) | One-page comparison of submitted deck claims vs what is actually built |
| [Pitch Notes](docs/demo/PITCH_NOTES.md) | 3-minute pitch outline, problem/solution, 3 proof points, closing line |
| [Demo Day Checklist](docs/demo/CHECKLIST_DEMO_DAY.md) | Before-the-event and 10-minutes-before preparation checklist |
| [Docs Index](docs/README.md) | Full index of architecture, security, API, OpenAPI, i18n, learning, load test, and QA docs |

### Demo Checkpoint Scripts (Non-Production Only)
Advance Ramesh or Sneha without extra clicking (explicit `--target` required; refuse `ENVIRONMENT=production`):
```powershell
python scripts/demo_step_ramesh_break_promise.py --target demo\stage_demo.db
python scripts/demo_step_sneha_nudge.py --target demo\stage_demo.db
```

## Architecture

```mermaid
flowchart LR
    User["Agent (390px PWA) / Manager (1280px) / Borrower (/pay/:token)"]
    LB["TLS Reverse Proxy / HTTPS"]
    Nginx["frontend (Nginx:1.27-alpine)\nSPA + Security Headers + /api proxy"]
    API["app (FastAPI + Uvicorn workers)\nREST API + JWT + Webhooks"]
    Worker["worker (python -m app.worker)\nDistributed job lock"]
    PG[("PostgreSQL 16 / SQLite demo\nAlembic + advisory locks")]
    Redis[("Redis 7\nRate limits + job locks + public pin cache")]

    User --> LB --> Nginx
    Nginx -- "/api/*" --> API
    API --> PG
    API --> Redis
    Worker --> PG
    Worker --> Redis
```

See [docs/architecture.md](docs/architecture.md) for sequence diagrams and module design, and [docs/openapi.json](docs/openapi.json) (`78` paths) for the generated API contract.

## Screenshots

All screenshots below are real captures stored in `docs/qa-screenshots/`:

| Agent Mobile Worklist (`390px`) | Agent Case Detail (`390px`) | Public Borrower Payment Link (`390px`) |
| --- | --- | --- |
| ![Agent worklist](docs/qa-screenshots/modp-agent-worklist-390.png) | ![Agent case detail](docs/qa-screenshots/modp-agent-case-390.png) | ![Borrower payment page](docs/qa-screenshots/modp-pay-390.png) |

| Manager Overview (`1280px`) | Manager Case Drawer (`1280px`) | Learning Loop (`1280px`) |
| --- | --- | --- |
| ![Manager overview](docs/qa-screenshots/modp-mgr-overview-1280.png) | ![Manager case drawer](docs/qa-screenshots/modp-mgr-case-drawer-1280.png) | ![Learning page](docs/qa-screenshots/m9b-learning-pending-1280.png) |

| Offline Sync Complete (`390px`) | Audit Log (`1280px`) | Marathi Login (`1280px`) |
| --- | --- | --- |
| ![Offline sync complete](docs/qa-screenshots/07f-agent-sync-complete-390.png) | ![Audit trail](docs/qa-screenshots/07h-mgr-audit-sync-1280.png) | ![Marathi login](docs/qa-screenshots/m12-login-mr-1280.png) |

## Testing & Verification

```powershell
# Backend on SQLite AND throwaway Docker PostgreSQL
python scripts/run_tests_both_dbs.py --docker-pg

# Frontend unit tests, translation parity check, and production build
npm --prefix frontend test
npm --prefix frontend run i18n:check
npm --prefix frontend run build
```

Exact run outputs for the latest verification live in [docs/FINAL_REPORT.md](docs/FINAL_REPORT.md) and laptop Docker load-test measurements live in [docs/load-test.md](docs/load-test.md).

## Honest Limitations & What Is Not Built Yet
- **Mock integrations:** Payment gateway, SMS, WhatsApp, and email are mock services only.
- **No trained ML model:** Scoring uses transparent rule-based weights (`rules-v1`) plus human-approved `±20%` tuning from outcomes. No accuracy claims are made.
- **Basic suggested visit route only (not road routing):** `/agent/route` and `/map/trail?tab=route` order open field stops by straight-line (haversine) distance between approximate pin-code centres with no traffic, road network, or fuel/time/cost savings claims ([docs/route-planning.md](docs/route-planning.md)).
- **No enterprise SSO / native app:** Uses local JWT + PBKDF2-SHA256 (no SAML/OIDC SSO) and an installable PWA (no Capacitor/React Native app yet).
- **Draft translations & lexicon:** Hindi and Marathi UI catalogs, message templates, and the starter sentiment lexicon are AI-drafted and require native-speaker and compliance review before real use.
- **Production hardening pending:** External KMS/HSM, WORM external audit-hash anchoring, WAF, TLS termination, SIEM logging, VAPT/penetration test, and bank trial hosting are outside this hackathon build.
- **Browser GPS / Voice caveats:** Mobile GPS requires HTTPS or `localhost`. Browser `SpeechRecognition` requires Chrome/Edge + internet and may send audio to the browser vendor's speech service (RecoverIQ never records or stores audio).
- **Encryption scope:** `borrowers.phone`, `email`, `address`, and `borrower_notes.text` are encrypted at rest; `full_name`, `city`, `state`, `pin_code`, `preferred_language`, and `account_number` remain plaintext by design for search/routing/uniqueness (`account_number` is stripped from all API responses).

## Team & Credits
- **Team:** OBSEDIAN SQUAD — Thakur Shyamnarayan Engineering College (QUASAR 5.0 Hackathon, Fintech track)
- **Third-party libraries, tools & reference skills:** See [CREDITS.md](CREDITS.md) and [docs/SKILLS.md](docs/SKILLS.md).
- **Languages:** English (`en`), Hindi (`hi`, draft), Marathi (`mr`, draft) — see [docs/i18n.md](docs/i18n.md).
