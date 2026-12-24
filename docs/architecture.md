# RecoverIQ Architecture

## Deployment Architecture (Module P)

```mermaid
flowchart LR
    User["Agent (390px PWA) / Manager (1280px) / Borrower (/pay/:token)"]
    LB["Bank TLS Reverse Proxy / HTTPS"]
    Nginx["frontend (Nginx:1.27-alpine)\nSPA + Security Headers + /api proxy"]
    API["app (FastAPI + Uvicorn workers)\nENABLE_IN_APP_SCHEDULER=false"]
    Worker["worker (python -m app.worker)\nDistributed job lock"]
    PG[("postgres:16-alpine\nAlembic migrations + advisory locks")]
    Redis[("redis:7-alpine\nRate limits + job locks + public pin cache")]

    User --> LB --> Nginx
    Nginx -- "/api/*" --> API
    API --> PG
    API --> Redis
    Worker --> PG
    Worker --> Redis
```

## Module 1: Database Schema

SQLAlchemy 2.x declarative models configured for **SQLite** (demo, with `PRAGMA foreign_keys=ON`) and **PostgreSQL** (`DATABASE_URL`). All timestamps are stored and returned as timezone-aware **UTC** (`UTCDateTime`). All enums use `native_enum=False` with `validate_strings=True` for SQLite/PostgreSQL portability.

### Implementation Files
- `backend/app/core/database.py`: Engine factory, `SessionLocal`, `Base`, `UTCDateTime`, `get_db()`, `ensure_default_config()`, and `init_db()`.
- `backend/app/models/enums.py`: Shared string enums (`UserRole`, `CaseStatus`, `CaseChannel`, `ContactChannel`, `ContactStatus`, `PaymentMode`, `PaymentStatus`, `PromiseStatus`, `DisputeStatus`, `NoteSource`, `NoteSentiment`).
- `backend/app/models/users.py`: `User`, `Borrower`, `LoanAccount`.
- `backend/app/models/cases.py`: `Case`, `RiskScore`, `Allocation`, and `mark_case_paid_or_closed()`.
- `backend/app/models/engagement.py`: `Visit`, `ContactAttempt`, `Payment`, `PaymentLink`, `Promise`, `Dispute`, `BorrowerNote`.
- `backend/app/models/governance.py`: `AuditLog`, `RevokedToken`, `ConfigSetting`, and `DEFAULT_CONFIG_SETTINGS`.

### Module 2: Auth, RBAC & Hash-Chained Audit
- `backend/app/core/config.py`: `pydantic-settings` loader reading `.env` (requires `SECRET_KEY >= 16` chars, `ACCESS_TOKEN_EXPIRE_MINUTES=15`, `IDLE_TIMEOUT_MINUTES=15`, `MAX_FAILED_LOGINS=5`, `LOCKOUT_MINUTES=15`).
- `backend/app/core/security.py`: Stdlib `hashlib.pbkdf2_hmac` (`pbkdf2_sha256`, 600k iterations, random salt, constant-time compare), `PyJWT` HS256 tokens (`sub`, `role`, `jti`, `iat`, `exp`), DB-backed revocation check (`revoked_tokens`), `ROLE_HIERARCHY` (`EXECUTIVE > L1_MANAGER > L2_MANAGER > AGENT`), cycle-safe `get_visible_user_ids()`, `get_current_user`, and `require_roles(...)`.
- `backend/app/services/audit.py`: `log_action()` appends SHA-256 hash-chained `audit_logs` rows with recursive redaction of sensitive keys; `verify_audit_chain()` checks chain links and digests.
- `backend/app/routers/auth.py` & `backend/app/schemas/auth.py`: `/auth/login`, `/auth/logout`, `/auth/refresh`, `/auth/me`, and `/auth/test/{agent,manager,executive}`.
- `backend/seed/seed_users.py`: Idempotent DEMO-ONLY seed for `exec`, `l1manager`, `l2manager`, `agent1`, `agent2`, and `agent3`.

### Module 3: Case Intake, Risk Scoring & Ranked Queue
- `backend/app/models/cases.py`: `cases.channel` updated to nullable (`default=None`) so new cases stay unrouted until Module 4.
- `backend/app/utils/masking.py`: `mask_phone()` keeps only first 2 and last 3 digits (`98XXXXX210`).
- `backend/app/services/scoring.py`: `SCORING_WEIGHTS` dict (DPD 35, missed EMIs 20, overdue amount 15, broken promises 15, days since last payment 15), `calculate_risk_score()`, `get_score_band()` (`HIGH` 60+, `MEDIUM` 35-59, `LOW` <35), and append-only `record_risk_score()` (`rules-v1`).
- `backend/app/services/intake.py`: CSV validation, borrower/account upsert, single-case-per-account dedup/update/re-score, configurable `default_missed_emis` check, and hash-chained audit events with no PII.
- `backend/app/routers/cases.py` & `backend/app/schemas/cases.py`: `POST /cases/intake` (with optional `auto_route=true`), `GET /cases` (ranked queue + filters + pagination + role visibility via `get_visible_user_ids`), and `GET /cases/{id}`.
- `backend/seed/sample_cases.csv`: Demo-only CSV with 12 valid fictional rows (including Ramesh Patil & Sneha Kulkarni) plus 2 intentionally invalid rows for validation testing.

### Module 4: Channel Routing, Allocation, Reassignment & Workload Balancing
- `backend/app/core/config.py` & `backend/app/core/database.py`: `DEFAULT_DATABASE_URL` resolves to the absolute `<project>/backend/recoveriq.db` path independent of current working directory.
- `backend/app/models/governance.py`: Added idempotent defaults `field_score_threshold=50`, `max_cases_per_agent=25`, `dpd_buckets=1-30,31-60,61-90,90+`.
- `backend/app/services/routing.py`: Config-backed threshold/capacity/bucket readers, `get_dpd_bucket()`, `decide_channel()`, and `route_case()` (`FIELD` vs `DIGITAL`, leaving digital cases unassigned and `NEW`).
- `backend/app/services/allocation.py`: `run_routing_and_allocation()` (processes `risk_score DESC`, selects active visible pin-matching agent by `(open_workload, -performance_score, agent.id)`, neutral `0.5` performance when no history, logs `NO_AGENT_FOR_PIN`/`AGENTS_AT_CAPACITY`), `reassign_case()` (append-only `allocations` trail + RBAC/team/capacity checks), `get_workload_summary()`, `get_unassigned_field_cases()` (live reason computation, no schema change), `get_case_allocations()`, and `get_routing_config()`/`update_routing_config()`.
- `backend/app/routers/allocation.py` & `backend/app/schemas/allocation.py`: `/allocation/run`, `/allocation/workload`, `/allocation/unassigned`, `/cases/{id}/reassign`, `/cases/{id}/allocations`, and `/config/routing`.
- `backend/seed/seed_users.py`: Added `agent3` under `l2manager` covering Mumbai (`400001`, `400050`, `400068`) and Nagpur (`440001`, `440010`) pin codes.
- `backend/app/main.py`: Runs `init_db()` on FastAPI startup via lifespan, configures `CORSMiddleware` from `CORS_ORIGINS`, and mounts `auth`, `cases`, `allocation`, and `agent_actions` routers.
- `backend/init_db.py`: Standalone CLI script to initialize tables and default config rows.

### Module 5: Agent Mobile PWA & Action Endpoints
- **Backend additions:** `backend/app/core/config.py` (`CORS_ORIGINS`), `backend/app/schemas/agent_actions.py`, `backend/app/services/agent_actions.py`, `backend/app/routers/agent_actions.py` (`POST /cases/{id}/visits`, `POST /cases/{id}/calls`, `GET /cases/{id}/timeline`, `GET /agent/summary`).
- **Frontend foundation (`frontend/`):** Vite + React + React Router + plain CSS with OKLCH tokens (`tokens.css`, `base.css`, `app.css`) following Hallmark's daylight Cobalt adaptation (`app screen` scope). No heavy UI library and no API-caching service worker yet (offline sync is Module 5B).
- **Auth & idle session:** Token stored in `sessionStorage`, verified on load via `GET /auth/me`, refreshed every 10 minutes while active via `POST /auth/refresh`, auto-logout after 15 minutes of inactivity, role-based `RouteGuard` redirecting `AGENT` to `/agent` and other roles to `/dashboard` (`ComingSoonPage`).
- **Agent mobile screens (390px-first):** `AgentHomePage` (summary strip, URL-backed status/risk filters, ranked cards), `CaseDetailPage` (masked phone/email/area, loan metrics, risk reasons, browser GPS check-in, call log, score history, merged timeline), `ProfilePage` (role, pin codes, logout), and installable `manifest.webmanifest` + original geometric icons (`public/icons/`).

### Module 6: Digital Nudges & Payments (MOCK Providers)
- **Step 0 fixes:** `GET /cases` tie-breaks equal `risk_score` by `dpd DESC, overdue_amount DESC, id ASC`; `mask_email()` (`a*****@domain`) and `mask_address()` (city + pin only) apply for `AGENT` responses in `GET /cases/{id}`; `mask_account()` (`XXXX-1234`) masks receipts.
- **Config & schema:** Added `ENVIRONMENT` alias (`APP_ENV` fallback), `GATEWAY_WEBHOOK_SECRET` (production startup validator requires 16+ chars; never hardcoded), `PUBLIC_APP_URL`, CORS `Idempotency-Key` header, idempotent `config_settings` defaults (`timezone=Asia/Kolkata`, `nudge_channels_order=WHATSAPP,SMS,EMAIL`, `payment_link_ttl_hours=72`), and nullable `payments.payment_link_id` (upgraded idempotently in `init_db()`).
- **Nudge engine:** `backend/app/services/nudge_templates.py` (single fair-practice template file with company placeholder and opt-out line) and `backend/app/services/nudges.py` (`NudgeProvider` interface with `MOCK` WhatsApp/SMS/Email providers, timezone-aware quiet hours via stdlib `zoneinfo`, 7-day `SENT` cap, non-prod `at` override).
- **Payments, signed webhooks & receipts:** `backend/app/services/payments.py` derives `amount_paid` and `amount_due` from `SUM(CONFIRMED payments)` against `loan_accounts.overdue_amount` (preserving Module 4 performance scoring and CSV re-intake safety). `POST /mock-gateway/pay` (disabled in production) signs and dispatches a real ASGI `POST /webhooks/gateway` request so HMAC verification, atomic locking/checking, idempotency, partial-payment handling, `mark_case_paid_or_closed()`, link expiry marking, mock receipt logging, and hash-chained auditing execute identically to a real gateway.
- **Frontend:** Standalone public `/pay/:token` (`PayPage.jsx`, no login/app chrome, visible demo label, all states) plus on-spot **Collect payment** (with `Idempotency-Key`, double-submit guard, status polling, and `ReceiptBox`) and **Contact history** on `CaseDetailPage.jsx`.

### Payment & Confirmation Flow

```mermaid
sequenceDiagram
    participant Mgr as Manager / Agent
    participant Bor as Borrower (/pay/:token)
    participant API as FastAPI Backend
    participant GW as Mock Gateway (dev only)
    participant DB as SQLite / PostgreSQL

    Mgr->>API: POST /cases/{id}/nudges (at?)
    API->>DB: Check quiet hours (Asia/Kolkata) & 7d cap
    alt Allowed
        API->>DB: Create PaymentLink + ContactAttempt (MOCK SENT) + audit
        API-->>Mgr: Payment link URL (/pay/{token})
    else Blocked
        API->>DB: Store BLOCKED_* attempt + audit NUDGE_BLOCKED
    end

    Bor->>API: GET /pay/{token} (no login)
    API-->>Bor: first_name, amount_due, expiry (no PII)
    Bor->>API: POST /pay/{token}/initiate (Idempotency-Key)
    API->>DB: Upsert Payment (INITIATED) + audit
    API-->>Bor: payment_id, gateway_reference

    Bor->>GW: POST /mock-gateway/pay (SUCCESS|FAILED)
    GW->>API: POST /webhooks/gateway (HMAC-SHA256 X-Gateway-Signature)
    API->>DB: Verify signature, check duplicate & amount mismatch
    alt Valid SUCCESS (single transaction)
        API->>DB: Set CONFIRMED + flush()
        API->>DB: If amount_due == 0 -> mark_case_paid_or_closed(PAID) & mark links used_at
        API->>DB: Log MOCK receipt ContactAttempt + RECEIPT_ISSUED audit
    else Valid FAILED
        API->>DB: Set FAILED (case unchanged) + audit
    end

    Bor->>API: Poll GET /pay/{token}/payments/{payment_id}
    API-->>Bor: CONFIRMED -> fetch GET /pay/{token}/receipt
```

### Module 7: Promise-to-Pay, Broken-Promise Escalation & Disputes
- **Schema & config upgrades:** Added `PromiseStatus.CANCELLED`, `ContactStatus.SKIPPED`, `DisputeReasonCode`, `DisputeOutcome`, `EscalationAction`, `loan_accounts.broken_promises` (default `0`, preserved across CSV re-intake via `max(stored, csv, db_broken)`), `cases.next_action`/`next_action_note`, `promises` metadata (`note`, `cancel_reason`, `created_at`, `resolved_at`), `disputes` metadata (`reason_code`, `created_by`, `resolution_outcome`, `resolution_note`, `resolved_by`, `created_at`, `resolved_at`), and config defaults `promise_max_days=14`, `promise_grace_hours=24`, `promise_check_minutes=15`. All new columns are upgraded idempotently in `init_db()`.
- **Services & scheduler:** `backend/app/services/promises.py` manages creation, cancellation, idempotent per-promise `check_promises()` (atomic conditional `UPDATE ... WHERE status='OPEN'`), L2-to-L1 manager escalation, score recomputation via `scoring.py` (append-only `risk_scores`), and manager acknowledgement. `backend/app/services/disputes.py` manages agent dispute raising, role-scoped reads, and owner/higher-manager resolution. `backend/app/main.py` runs an `asyncio` periodic promise check every `promise_check_minutes` when `ENVIRONMENT != "test"` (no extra packages).
- **Nudge & timeline touchpoints:** `nudges.py` stores `ContactStatus.SKIPPED` when a case is `DISPUTED` or has an `OPEN` promise more than 1 day away, and sends a fair-practice reminder template on the day before `promised_date` while respecting quiet hours and frequency caps. `agent_actions.py` merges `PROMISE` and `DISPUTE` events into `GET /cases/{id}/timeline`.
- **Frontend (agent case detail only):** `PromiseSection.jsx`, `DisputeSection.jsx`, icon + text status chips (`StatusChip`, `EscalationChip`, `PromiseStatusChip`, `DisputeStatusChip`), inline cancel confirmation, and `Escalated` chip on worklist cards.

### Module 8A: Manager Web App (Laptop Layout, No Charts or Live Map)
- **Backend additions:** `GET /agents` (`allocation.py`) returns team agents with open/capacity counts and no contact details. `backend/app/routers/config.py`, `schemas/config.py`, and `services/config.py` expose whitelisted `GET/PUT /config/settings` (L2 read-only, L1/EXEC write, `extra="forbid"`, `is_production` flag) and `POST /config/reclassify` (`DEFAULTS_RECLASSIFIED` audit). `GET /cases` adds role-scoped `q` search, `channel`/`risk_band` filters, whitelisted sorting, `case_reference`, `masked_account`, `assigned_agent_name`, and batched `last_activity_at`. `GET /escalations` enriches items from `AuditLog` with `score_before`, `score_after`, `acknowledged_by`, and `acknowledged_at`.
- **Manager shell & masking:** `ManagerLayout.jsx` replaces `ComingSoonPage.jsx` with a 1280px-first sidebar + top bar shell (compact at 1024px), `IdleWarningModal.jsx` (1-minute warning with "Stay signed in" backed by `AuthContext.jsx`), `ApiErrorState.jsx` with Retry, `ModalDialog.jsx`, and defensive UI masking helpers (`frontend/src/utils/masking.js`) so no full phone, email, street address, or account number renders anywhere in the manager UI.
- **Manager screens:** `CasesPage.jsx` + `CaseDrawer.jsx`, `IntakePage.jsx` (drag-and-drop CSV, `auto_route`, skipped-row CSV download), `AllocationPage.jsx` + `ReassignDialog.jsx` + `AllocationHistoryDialog.jsx` (confirmation + double-submit guard, dev-only `at` override stripped from production builds), `EscalationsPage.jsx`, `DisputesPage.jsx` (explicit non-Paid reminder), and `SettingsPage.jsx` (grouped inline validation, L2 read-only mode, `Reclassify defaults` confirmation). Styled with Cobalt daylight OKLCH tokens in `frontend/src/styles/manager.css` (zero new packages).

### Module 8B: Overview Dashboards, Live Shift Tracking, Field Map & Agent Progress
- **Schema & config:** Added `agent_shifts` and `agent_locations` (`backend/app/models/tracking.py`, exported via `models/__init__.py`, created idempotently by `init_db()`). Added `location_retention_days=7` and illustrative cost defaults (`cost_per_visit=250`, `cost_per_nudge=2`, `cost_per_call=15`) to `DEFAULT_CONFIG_SETTINGS` and `config.py` whitelist. Added `backend/seed/pincode_coords.csv` (illustrative pin-code centres; no external geocoding).
- **Live location service (`services/location.py`, `routers/location.py`):** Shift-gated GPS ingestion (`409` off-shift, 15s rate limit returning `stored=false`, server UTC timestamps), `LIVE` vs `STALE` (>10 min) team-scoped feed, single-day trail (`404` out of scope, `LOCATION_VIEWED` audit), and `cleanup_old_locations()` invoked by the periodic lifespan loop in `main.py`. Zero coordinates stored in `audit_logs`.
- **Metrics & progress service (`services/metrics.py`, `routers/dashboard.py`):** Real SQL aggregations strictly counting `CONFIRMED` payments for `/dashboard/summary`, `/dashboard/ageing`, `/dashboard/cost-per-recovery` (returns formula + inputs, `null` when nothing collected), `/dashboard/agents` (real leaderboard incl. zero-activity agents), `/dashboard/activity` (first name + `CASE-xxxx`), `/dashboard/map-cases` (pin-code lookup only), `/dashboard/portfolio` (`L1_MANAGER`/`EXECUTIVE`), and `/agent/progress` (self-only stats + rank/total).
- **Frontend (`leaflet` only, plain SVG charts):** Added `Charts.jsx` (plain SVG ageing chart with data table fallback + breakdown bars), `LeafletMap.jsx` (plain Leaflet wrapper with OpenStreetMap attribution, `tileerror` notice, shape+text pins, no `react-leaflet`), `OverviewPage.jsx` (new manager landing route `/overview`), `LiveMapPage.jsx` (`/map`, 15s auto-refresh + pause, no history), `AgentTrailPage.jsx` (`/map/trail`), `AgentsPage.jsx` (`/agents`), `useShiftLocation.js` (30s visibility-gated sender stopping on End shift/hidden tab/logout/idle logout), `AgentHomePage.jsx` shift bar, and `AgentProgressPage.jsx` (`/agent/progress`) in the 3-column bottom nav.
- **Demo seed:** `backend/seed/demo_activity.py` (refuses production, supports `--cleanup`) populates shifts and illustrative pings near assigned pin codes for `agent1`–`agent3`.

### Module 9A: Security, Masking, Encryption at Rest, Audit Screen & Borrower Opt-Out
- **Central API masking (`app/utils/masking.py`):** `apply_masking(role, data)` strips raw `account_number` and enforces identical masked `phone`, `email`, `address` (city + pin), and `masked_account` across all internal roles (`AGENT`, `L2_MANAGER`, `L1_MANAGER`, `EXECUTIVE`). `mask_phone()` is idempotent so repeated passes never collapse masked numbers.
- **Audited phone reveal (`routers/cases.py`, `CaseDetailPage.jsx`, `CaseDrawer.jsx`):** `POST /cases/{id}/reveal-contact` returns the full phone once (`Cache-Control: no-store`, 20/hr/agent cap, assigned open case only, `CONTACT_REVEALED` audit without phone). Frontend holds the number in React memory for 30 seconds with a `tel:` link and never persists it to browser storage or URL.
- **Encryption at rest & blind index (`app/core/encryption.py`, `models/users.py`, `migrate_encrypt_pii.py`):** Uses `cryptography` `Fernet` / `MultiFernet` via SQLAlchemy `EncryptedString` (`enc:v1:` prefix) for `borrowers.phone`, `email`, and `address`, plus indexed `borrowers.phone_hash = HMAC-SHA256(BLIND_INDEX_KEY, normalized_phone)` kept in sync via SQLAlchemy events for intake deduplication. Plaintext fields (`full_name`, `city`, `state`, `pin_code`, `loan_accounts.account_number`) and key-rotation instructions are documented honestly in [docs/security.md](security.md).
- **Read-only audit screen (`routers/audit.py`, `AuditPage.jsx`, `scripts/tamper_demo.py`):** Exposes `GET /audit` (team-scoped, filtered, paginated), `GET /audit/verify`, and `GET /audit/export.csv` (`L1_MANAGER`/`EXECUTIVE`). No write/edit/delete audit routes exist. `scripts/tamper_demo.py` proves tamper detection on a disposable copy (refuses production).
- **Borrower opt-out (`models/users.py`, `services/payments.py`, `services/nudges.py`, `PayPage.jsx`, `CaseDrawer.jsx`):** Adds `do_not_contact`, `do_not_contact_at`, `do_not_contact_source` (`BORROWER_LINK` | `MANAGER`) via idempotent `init_db()` upgrade. Opt-out skips digital reminders (`SKIPPED` / `DO_NOT_CONTACT`) while keeping the debt balance, payment link usability, and field visits intact.
- **Smoke-test fixes (`docs/qa-report.md`):** Added `pluralize()` helper across manager/agent count labels, sorted Leaflet case markers ascending by risk band with `zIndexOffset` so `HIGH` stays on top, and derived drawer `Broken promises` from `detail.reasons` so it can never disagree with score reasons.

### Module 10: Borrower Notes, Rule-Based Sentiment & Multilingual Reminders
- **Schema upgrades (idempotent in `init_db()`):** Extended `borrower_notes` with encrypted `text` (`EncryptedString`), `reason_code`, `stated_promise_date` (informational only), `sentiment_score`, `sentiment_matches` (JSON), `sentiment_original`, `sentiment_original_score`, `sentiment_override_reason`, `sentiment_overridden_by`, `sentiment_overridden_at`; added nullable `contact_attempts.language`; added `sentiment_positive_threshold=0.25`, `sentiment_negative_threshold=-0.25`, and `sentiment_min_notes=3` to `config_settings`.
- **Rule-based sentiment (`services/sentiment.py`, `data/sentiment_lexicon.json`):** Unicode-safe tokenizer keeping Devanagari matras intact, longest-first multi-word phrase matching, clause splitting, intensifier weighting (`1.5x`), and pre-/post-negation windows (SOV-aware for Hindi/Marathi). Starter lexicon drafted for demo, to be reviewed by native speakers before real use; mtime-cached JSON allows tuning word lists without code edits.
- **Notes & sentiment view (`services/notes.py`, `routers/notes.py`, `services/sentiment_view.py`, `routers/dashboard.py`):** Agent-only verbatim capture (`POST /cases/{id}/notes`, never creates promises or settles cases), scoped read (`GET /cases/{id}/notes`), manager override preserving original value (`POST /notes/{id}/sentiment-override`), and scoped `/dashboard/sentiment` deriving state/city strictly from `pincode_coords.csv` with privacy-floor suppression.
- **Multilingual templates & UI (`data/nudge_templates.json`, `services/nudge_templates.py`, `data/payTranslations.js`):** Templates for `en`, `hi`, `mr` (fallback `en`) carrying fair-practice tone, mock label, payment link, and `STOP` opt-out; Hindi/Marathi drafted for demo pending native-speaker review. Agent UI (`BorrowerNoteSection.jsx`) uses browser `SpeechRecognition` with editable transcript and no audio recording; Manager UI (`SentimentPage.jsx`, `SentimentMap.jsx`, `CaseDrawer.jsx`) renders shape+text Leaflet mood bubbles; system Devanagari font fallback stack avoids external font downloads.
- **Demo seed:** `backend/seed/demo_notes.py` (refuses production, `--cleanup`) adds sample notes across Pune, Nashik, Mumbai, Nagpur, Bengaluru (Karnataka), and Ahmedabad (Gujarat, intentionally below privacy floor) via normal intake (`DEMO-M10-*`).

### Module 5B: Offline Mode & Safe Sync (Agent App)
- **Backend additions:** Nullable unique `client_action_id` (`VARCHAR(64)`, unique index) and nullable `captured_at` (`UTCDateTime`) upgraded idempotently in `init_db()` on `visits`, `contact_attempts`, `borrower_notes`, and `promises`. Shared helpers live in `backend/app/utils/offline.py`. Existing online services gain idempotency + `IntegrityError` rollback/re-query + `recorded_offline` detection (`>120s` behind server UTC). `backend/app/routers/sync.py` + `services/sync.py` + `schemas/sync.py` expose `POST /sync/batch` (`AGENT` only, max 50 items, 256 KB body limit, per-item validation, counts-only `SYNC_BATCH_APPLIED` audit). `get_case_timeline()` adds deterministic `TIMELINE_EVENT_PRIORITY` secondary sorting.
- **Frontend offline layer (zero new packages):** Hand-written `frontend/public/sw.js` (production-only via `src/offline/registerSW.js`, precache manifest injected by a tiny Vite `writeBundle` plugin, never caches API responses), `src/offline/privacy.js` (masking + token/password/other-agent-note stripping), `src/offline/idb.js` (IndexedDB stores `worklist`, `cases`, `outbox`, `sync_log`), `src/offline/syncEngine.js` (batching, exponential backoff `2s..60s`, atomic confirm-before-delete), and `src/context/OfflineContext.jsx` (online/offline listeners, mutex, auto-refresh).
- **Offline UI:** `SyncStatusChip`, `OfflineBanner`, `LogoutConfirmModal`, `SyncPage` (`/agent/sync`), `ScrollToTop`, offline-disabled payments/phone reveal/disputes/start-shift/voice controls (`"Needs a connection"`), and immediate `"Waiting to sync"` display on queued visits, calls, notes, and promises.

### Offline & Safe Sync Flow

```mermaid
sequenceDiagram
    participant Ag as Agent Device (390px PWA)
    participant SW as Service Worker (app shell only)
    participant IDB as IndexedDB (masked cache + outbox)
    participant API as FastAPI Backend (/sync/batch)
    participant DB as SQLite / PostgreSQL

    Ag->>API: Load worklist & case detail (online)
    API-->>Ag: Masked responses (no raw account / revealed phone)
    Ag->>IDB: Sanitize & cache (own notes only)
    SW-->>SW: Cache static JS/CSS/HTML/icons only (no API)

    Note over Ag,SW: Network drops (Offline)
    Ag->>SW: Reload /agent
    SW-->>Ag: Serve cached /index.html + /assets/*
    Ag->>IDB: Read worklist & case cache ("Showing saved data from [time]")
    Ag->>IDB: Save VISIT / CALL / NOTE / PROMISE with UUID client_action_id + captured_at
    IDB-->>Ag: Show "Waiting to sync" immediately (payments/reveal/disputes/shift disabled)

    Note over Ag,API: Connection returns (online event / backoff retry / Sync now)
    Ag->>API: POST /sync/batch (up to 50 items, Bearer JWT)
    loop Per item (independent validation)
        API->>DB: Lookup client_action_id & verify case ownership
        alt Already applied for same agent/case
            API-->>API: DUPLICATE_IGNORED (no new row)
        else Unassigned / stale promise / forbidden type
            API-->>API: REJECTED + safe reason
        else Valid
            API->>DB: Reuse record_visit / record_call / create_borrower_note / create_promise
            API-->>API: APPLIED (server UTC truth, recorded_offline flag)
        end
    end
    API->>DB: Append SYNC_BATCH_APPLIED audit (counts only, no PII)
    API-->>Ag: Per-action results list (Cache-Control: no-store)
    Ag->>IDB: Move APPLIED/DUPLICATE_IGNORED to sync_log, then remove from outbox
    Ag->>IDB: Keep REJECTED with reason until agent clicks Dismiss
    Ag->>API: Refresh cached worklist & case detail
```

### Promise Lifecycle

```mermaid
stateDiagram-v2
    [*] --> OPEN : POST /cases/{id}/promises (Case -> PROMISE_MADE)
    OPEN --> CANCELLED : POST /promises/{id}/cancel (reason required, Case -> ASSIGNED/IN_PROGRESS)
    OPEN --> KEPT : check_promises() covered by confirmed payments <= grace deadline (Case NOT marked PAID)
    OPEN --> BROKEN : check_promises() after promised_date + grace_hours (unpaid)
    BROKEN --> [*] : broken_promises +1, new risk_scores row, escalated_to L2/L1, Case -> ASSIGNED/IN_PROGRESS, next_action=ESCALATED_TO_MANAGER
    KEPT --> [*]
    CANCELLED --> [*]
```

### Module 9B: Learning Loop, Score Override, Sync Token & Hardening
- **Schema & config (20 tables total):** Added `scoring_suggestions` (`models/governance.py`) and `case_score_overrides` (`models/cases.py`), plus `SuggestionStatus` / `CaseOutcome` enums (`models/enums.py`) and config defaults (`scoring_model_version=rules-v1`, `scoring_weight_*`, `learning_min_cases=20`, `learning_retention_days=365`).
- **Config-backed scoring & fairness guard (`services/scoring.py`):** Loads active weights and version from `config_settings` (`intake.py` and `promises.py` read them automatically), defines `ALLOWED_SCORING_FACTORS`, `FACTOR_WEIGHT_CAPS`, and `FORBIDDEN_SCORING_INPUTS`, and enforces `validate_scoring_inputs()` to ban language, state, city, pin code, and protected attributes.
- **Learning loop (`services/learning.py`, `routers/learning.py`, `data/next_actions.json`):** Deterministic confirmed-outcome classification (7 buckets), band/factor separation analytics, `±20%` inward-rounded suggestions gated by `learning_min_cases`, atomic approve/reject with version bump and zero auto-rescoring, explicit open-case rescoring preserving `risk_scores` history and skipping `PAID`/`CLOSED`, read-only next-best-action hints, and retention cleanup (`cleanup_expired_learning_records()` invoked in `main.py` lifespan loop).
- **Score overrides (`services/overrides.py`, `routers/cases.py`, `routing.py`, `allocation.py`):** Portable correlated subquery `effective_score_sql_expr()` drives queue ordering, band filtering, and routing/allocation from active overrides without mutating `cases.risk_score` or `risk_scores`. `L2_MANAGER` limited to own team and `±30` points; `expire_stale_score_overrides()` runs periodically in `main.py`; audits carry IDs and numbers only.
- **Strict sync token & offline auth (`core/security.py`, `routers/auth.py`, `idb.js`, `AuthContext.jsx`, `OfflineContext.jsx`):** `token_use="access"` (`15m`) vs `AGENT`-only `token_use="sync"` (`sync_token_hours=8`, accepted solely on `POST /sync/batch` and `POST /auth/logout` self-revocation). Stored in memory + Web Crypto non-extractable AES-GCM `meta` store in IndexedDB (`DB_VERSION = 2`), wiped on logout/idle/user switch/expiry; reload-after-idle restores and revokes the sync token server-side.
- **Hardening & concurrency (`core/rate_limit.py`, `core/config.py`, `main.py`, `services/sync.py`):** Proxy-aware single-instance in-memory sliding-window rate limiter (multi-instance requires Redis), API security headers + `Cache-Control: no-store` on authenticated JSON prefixes, eager production secret validation (`len>=32`, entropy, key separation) in `lifespan`, and `_SYNC_AUDIT_LOCK` serializing in-process `SYNC_BATCH_APPLIED` hash-chain appends.
- **Frontend UI (zero new packages):** `LearningPage.jsx` (`/learning`, L2 read-only), `ScoreOverridePanel.jsx`, `NextActionsList.jsx`, `OverrideChip` / `SuggestionStatusChip` / `NextActionPriorityChip` in `StatusChip.jsx`, `CasesPage.jsx` marker, and `CaseDetailPage.jsx` read-only hints and override banner.
- **Demo seed:** `backend/seed/demo_outcomes.py` (26 `DEMO-M9B-*` accounts covering all 7 outcomes, idempotent, refuses production, `--cleanup`).

### Tables (20)

| # | Table | Key Columns & Constraints |
|---|-------|---------------------------|
| 1 | `users` | `id`, `username` (UNIQUE), `password_hash`, `full_name`, `role` (`AGENT`, `L2_MANAGER`, `L1_MANAGER`, `EXECUTIVE`), `manager_id` (self FK), `pin_codes` (JSON), `is_active`, `failed_login_count`, `locked_until`, `last_login_at` |
| 2 | `borrowers` | `id`, `full_name`, `phone` (encrypted `enc:v1:`), `phone_hash` (HMAC-SHA256, INDEX), `email` (encrypted `enc:v1:`), `address` (encrypted `enc:v1:`), `city`, `state`, `pin_code` (INDEX), `preferred_language`, `do_not_contact` (bool default `false`), `do_not_contact_at` (UTC), `do_not_contact_source` (`BORROWER_LINK` / `MANAGER`) |
| 3 | `loan_accounts` | `id`, `account_number` (UNIQUE), `borrower_id` (FK), `loan_amount`, `emi_amount`, `overdue_amount`, `missed_emis`, `dpd` (INDEX), `broken_promises` (>= 0 default 0), `last_payment_date` |
| 4 | `cases` | `id`, `account_id` (FK, UNIQUE), `status` (`CaseStatus`, INDEX), `channel` (`FIELD`, `DIGITAL`, nullable until Module 4 routing), `risk_score` (0-100 check), `is_default`, `assigned_agent_id` (FK, INDEX), `next_action`, `next_action_note`, `created_at`, `updated_at` |
| 5 | `risk_scores` | `id`, `case_id` (FK), `score` (0-100 check), `reasons` (JSON list), `model_version`, `created_at` (append-only history) |
| 6 | `allocations` | `id`, `case_id` (FK), `agent_id` (FK), `allocated_by` (FK), `reason`, `created_at` |
| 7 | `visits` | `id`, `case_id` (FK), `agent_id` (FK), `checkin_time`, `latitude`, `longitude`, `outcome`, `notes`, `client_action_id` (nullable UNIQUE), `captured_at` (UTC, nullable) |
| 8 | `contact_attempts` | `id`, `case_id` (FK), `channel` (`SMS`, `WHATSAPP`, `EMAIL`, `CALL`, `VISIT`), `status` (`SENT`, `BLOCKED_QUIET_HOURS`, `BLOCKED_FREQUENCY_CAP`, `SKIPPED`, `FAILED`), `message`, `language` (nullable), `sent_at`, `client_action_id` (nullable UNIQUE), `captured_at` (UTC, nullable) |
| 9 | `payments` | `id`, `case_id` (FK), `payment_link_id` (FK, nullable), `amount` (> 0 check), `mode` (`LINK`, `ON_SPOT`), `idempotency_key` (UNIQUE), `gateway_reference`, `status` (`INITIATED`, `CONFIRMED`, `FAILED`), `confirmed_at` |
| 10 | `payment_links` | `id`, `case_id` (FK), `token` (UNIQUE), `expires_at`, `used_at` |
| 11 | `promises` | `id`, `case_id` (FK), `promised_date`, `promised_amount` (> 0 check), `note`, `status` (`OPEN`, `KEPT`, `BROKEN`, `CANCELLED`), `cancel_reason`, `escalated_to` (FK), `created_by` (FK), `created_at`, `resolved_at`, `client_action_id` (nullable UNIQUE), `captured_at` (UTC, nullable) |
| 12 | `disputes` | `id`, `case_id` (FK), `reason_code`, `reason`, `status` (`OPEN`, `IN_REVIEW`, `RESOLVED`, `REJECTED`), `owner_id` (FK), `created_by` (FK), `resolution_outcome`, `resolution_note`, `resolved_by` (FK), `created_at`, `resolved_at` |
| 13 | `borrower_notes` | `id`, `case_id` (FK), `agent_id` (FK), `text` (encrypted `enc:v1:`), `language`, `source` (`TYPED`, `VOICE`), `reason_code`, `stated_promise_date` (informational only), `sentiment` (`POSITIVE`, `NEUTRAL`, `NEGATIVE`), `sentiment_score`, `sentiment_matches` (JSON), `sentiment_original`, `sentiment_original_score`, `sentiment_override_reason`, `sentiment_overridden_by`, `sentiment_overridden_at`, `created_at`, `client_action_id` (nullable UNIQUE), `captured_at` (UTC, nullable) |
| 14 | `audit_logs` | `id`, `actor_id` (FK), `actor_role`, `action`, `entity_type`, `entity_id`, `details` (JSON), `created_at`, `prev_hash`, `hash` (UNIQUE) |
| 15 | `config_settings` | `id`, `key` (UNIQUE), `value` (includes routing, nudges, promises, sentiment, `scoring_model_version=rules-v1`, `scoring_weight_*`, `learning_min_cases=20`, `learning_retention_days=365`) |
| 16 | `revoked_tokens` | `id`, `jti` (UNIQUE), `expires_at` (UTC), `revoked_at` (UTC) (added in Module 2 for logout revocation) |
| 17 | `agent_shifts` | `id`, `agent_id` (FK, INDEX), `started_at` (UTC), `ended_at` (UTC, nullable — active when NULL) |
| 18 | `agent_locations` | `id`, `agent_id` (FK, INDEX), `shift_id` (FK, INDEX), `latitude` (-90..90), `longitude` (-180..180), `accuracy_m` (>=0), `recorded_at` (UTC, INDEX, 7-day retention) |
| 19 | `scoring_suggestions` | `id`, `factor`, `current_weight`, `proposed_weight`, `evidence` (JSON, zero PII), `status` (`PENDING`, `APPROVED`, `REJECTED`), `created_at`, `decided_by` (FK), `decided_at`, `decision_note` |
| 20 | `case_score_overrides` | `id`, `case_id` (FK, INDEX), `original_score`, `override_score`, `reason` (scrubbed), `created_by` (FK), `created_at`, `expires_at` (UTC, INDEX), `revoked_at` (UTC), `revoked_by` (FK), `expired_audited_at` (UTC) |

### Enforced Schema & Domain Rules
- **Uniqueness:** `cases.account_id`, `payments.idempotency_key`, `payment_links.token`, `loan_accounts.account_number`, `users.username`, `audit_logs.hash`, `config_settings.key`.
- **Indexes:** `cases.status`, `cases.assigned_agent_id`, `borrowers.pin_code`, `loan_accounts.dpd` (plus FK/lookup indexes on child tables).
- **Settlement Guard:** A case may become `PAID` or `CLOSED` only via `mark_case_paid_or_closed(session, case, target_status, payment_id=None)`, which verifies a `CONFIRMED` payment exists for that case.
- **No Borrower Login:** `borrowers` is separate from `users`; borrowers pay via one-time `payment_links.token`.

### Entity-Relationship Diagram

```mermaid
erDiagram
    users ||--o{ users : manages
    users ||--o{ cases : assigned_to
    users ||--o{ allocations : agent_or_allocator
    users ||--o{ visits : conducts
    users ||--o{ promises : creates_or_escalates
    users ||--o{ disputes : owns
    users ||--o{ borrower_notes : authors
    users ||--o{ audit_logs : acts

    borrowers ||--o{ loan_accounts : holds
    loan_accounts ||--o| cases : has_one

    cases ||--o{ risk_scores : scores_history
    cases ||--o{ allocations : allocation_history
    cases ||--o{ visits : visits
    cases ||--o{ contact_attempts : contacts
    cases ||--o{ payments : payments
    cases ||--o{ payment_links : links
    cases ||--o{ promises : promises
    cases ||--o{ disputes : disputes
    cases ||--o{ borrower_notes : notes
```

### Module R: Suggested Visit Route (Straight-Line Suggestion Only)
- **Backend (`services/routing_plan.py`, `schemas/routing_plan.py`, `routers/routing_plan.py`):** Exposes `GET /agent/route-plan` (`AGENT`, own open `FIELD` cases) and `GET /manager/agents/{id}/route-plan` (scoped managers, `ROUTE_PLAN_VIEWED` audit with IDs/counts only). Uses haversine straight-line distance between approximate pin-code centres from `backend/seed/pincode_coords.csv` (never external geocoding or road routing). Start point prefers a fresh active-shift ping (`<= STALE_AFTER_MINUTES`), else the first mapped assigned pin-code centre, else `NONE`. Orders up to `route_max_stops` (`25`, cap `1..100`) using deterministic priority-weighted nearest neighbour + 2-opt (`1.0s` time cap), excluding `PAID`/`CLOSED`/`DISPUTED` and future `OPEN` promises, separating unmapped pins into `location_unknown`, and flagging outside-visit-window times without hiding the plan.
- **Config (`config_settings`):** `route_max_stops` (`25`), `route_risk_weight` (`1.00`), `route_distance_weight` (`1.00`), editable by `L1_MANAGER`/`EXECUTIVE` in `/settings`.
- **Frontend (`RoutePlanView.jsx`, `RoutePlanPage.jsx`, `AgentTrailPage.jsx`, `LeafletMap.jsx`, `idb.js`):** Mobile-first `/agent/route` linked from the worklist (`AgentHomePage.jsx`) with offline `"saved route"` fallback in the existing IndexedDB `meta` store (`route_plan:<user_id>`, sanitized and cleared on logout). Manager **Route** tab lives inside `AgentTrailPage.jsx` (`?tab=route`), reusing the same `RoutePlanView` and `LeafletMap` numbered markers + dashed polyline. Full details: [docs/route-planning.md](route-planning.md).
