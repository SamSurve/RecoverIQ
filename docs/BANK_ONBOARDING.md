# RecoverIQ — Bank IT Onboarding & Integration Guide

Plain-language guide for a bank or NBFC IT, security, and operations team deploying and integrating RecoverIQ.

> **Honest status note:** RecoverIQ ships as a production-structured deployment (PostgreSQL, Redis, Docker, Alembic migrations, encrypted PII, hash-chained audit logs, role-based access). However, **payment gateway, SMS, WhatsApp, and email providers are MOCK implementations today**, and **SSO, WAF, HSM/KMS integration, and an external penetration test have not been completed yet**. See Section 10 before going live with real customer data.

---

## 1. Architecture Overview

- **Frontend (`frontend`)**: Static React PWA served by Nginx (`80`), handling single-page routing, baseline security headers, and proxying `/api/*` to the backend API on the same origin.
- **API (`app`)**: FastAPI + Uvicorn serving REST APIs, JWT auth, RBAC, masking, CSV intake, scoring, offline sync, and HMAC-signed webhooks. Connects to PostgreSQL and Redis.
- **Worker (`worker`)**: Separate process (`python -m app.worker`) running periodic promise checks, score-override expiry, location retention pruning, and learning-record cleanup under a distributed lock so multiple replicas never double-run jobs.
- **Database (`postgres`)**: PostgreSQL 16 (source of truth for cases, loans, payments, encrypted borrower PII, and hash-chained audit logs). SQLite remains supported for local development and tests only.
- **Cache / Coordinator (`redis`)**: Redis 7 storing shared sliding-window rate limits, distributed periodic-job locks, and read-only public pin-code coordinates (never personal or role-specific data).

---

## 2. System Requirements

- **OS:** Linux server (or Docker Desktop with WSL 2 for evaluation).
- **Container runtime:** Docker 24+ and Docker Compose v2+.
- **Minimum sizing (pilot):** 2 vCPU, 4 GB RAM, 20 GB SSD (more for PostgreSQL WAL/backups and audit retention).
- **Network:** Inbound HTTPS (`443`) terminated at your bank reverse proxy / load balancer forwarding to `frontend:80`. Do **not** expose PostgreSQL (`5432`), Redis (`6379`), or the backend API (`8000`) directly to the public internet.
- **Browser requirements:** Modern Chrome, Edge, or Safari. Field agents need **HTTPS** (or `localhost`) for browser GPS (`navigator.geolocation`).

---

## 3. Install with Docker Compose

1. Clone the repository onto the host and enter the directory.
2. Copy `.env.example` to `.env`:
   ```bash
   cp .env.example .env
   ```
3. Generate **unique, strong** secrets (run each command separately and paste into `.env`):
   ```bash
   # POSTGRES_PASSWORD
   python -c "import secrets; print(secrets.token_urlsafe(24))"
   # SECRET_KEY (JWT signing, >= 32 chars, distinct from other keys)
   python -c "import secrets; print(secrets.token_hex(32))"
   # GATEWAY_WEBHOOK_SECRET (>= 16 chars, distinct from SECRET_KEY)
   python -c "import secrets; print(secrets.token_hex(32))"
   # FIELD_ENCRYPTION_KEY (valid Fernet key)
   python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
   # BLIND_INDEX_KEY (HMAC-SHA256 blind index, distinct from SECRET_KEY)
   python -c "import secrets; print(secrets.token_hex(32))"
   ```
4. Set `ENVIRONMENT=production`, `SEED_DEMO_DATA=false`, and set `PUBLIC_APP_URL` and `CORS_ORIGINS` to your deployed HTTPS origin (for example `https://collections.yourbank.example`).
5. Start the stack:
   ```bash
   docker compose up --build -d
   ```
   The `app` container automatically runs `alembic upgrade head` and seeds default `config_settings` rows before passing `/ready`.
6. Verify health:
   ```bash
   curl -fsS http://localhost:8080/api/health
   curl -fsS http://localhost:8080/api/ready
   ```

---

## 4. Environment Variables

| Variable | Required in prod | Default | Purpose |
| --- | --- | --- | --- |
| `ENVIRONMENT` | Yes | `development` | Set `production` to enforce secret strength, disable mock gateway, disable `at` overrides, and refuse demo seeding. |
| `POSTGRES_DB` / `POSTGRES_USER` / `POSTGRES_PASSWORD` | Yes | `recoveriq` / `recoveriq` / *(none)* | PostgreSQL database credentials used by Compose. |
| `DATABASE_URL` | Yes | SQLite local path | SQLAlchemy URL (`postgresql+psycopg://...`). Composed automatically inside `docker-compose.yml`. |
| `DB_POOL_SIZE` / `DB_MAX_OVERFLOW` | No | `10` / `20` | SQLAlchemy pool size and overflow per worker process. |
| `DB_POOL_TIMEOUT` / `DB_POOL_RECYCLE` | No | `30` / `1800` | Pool checkout timeout (s) and connection recycle age (s). |
| `REDIS_URL` | Recommended | *(empty)* | Redis URL for distributed rate limiting, job locks, and public pin-code cache. |
| `PUBLIC_CACHE_TTL_SECONDS` | No | `3600` | TTL for public, non-PII pin-code coordinate cache. |
| `ENABLE_IN_APP_SCHEDULER` | No | `true` | Set `false` on API replicas when running the dedicated `worker` service. |
| `SECRET_KEY` | Yes | *(none)* | JWT signing secret (`>= 32` chars, high entropy). |
| `GATEWAY_WEBHOOK_SECRET` | Yes | *(none)* | HMAC-SHA256 webhook verification secret (`>= 16` chars, must differ from `SECRET_KEY`). |
| `FIELD_ENCRYPTION_KEY` | Yes | *(none)* | Fernet key (or comma-separated `new,old` for `MultiFernet` rotation). |
| `BLIND_INDEX_KEY` | Yes | *(none)* | HMAC-SHA256 key for `borrowers.phone_hash` (`>= 16` chars, must differ from `SECRET_KEY`). |
| `ACCESS_TOKEN_EXPIRE_MINUTES` / `IDLE_TIMEOUT_MINUTES` | No | `15` / `15` | Access token lifetime and idle timeout cap. |
| `SYNC_TOKEN_HOURS` | No | `8` | Scoped offline `POST /sync/batch` token lifetime for `AGENT`. |
| `MAX_FAILED_LOGINS` / `LOCKOUT_MINUTES` | No | `5` / `15` | Brute-force lockout threshold and duration. |
| `TRUST_PROXY_HEADERS` / `TRUSTED_PROXY_COUNT` | Behind proxy | `false` / `1` | Enable `true` **only** behind a trusted reverse proxy (e.g., bundled Nginx). |
| `LOGIN_RATE_LIMIT_PER_MINUTE` | No | `20` | Per-IP login rate limit (`429` + `Retry-After`). |
| `PUBLIC_APP_URL` / `CORS_ORIGINS` | Yes | localhost | Deployed origin used in borrower `/pay/{token}` links and CORS allowlist. |
| `SEED_DEMO_DATA` | No | `false` | Optional non-production seed flag; startup **fails** if `true` in `production`. |
| `UVICORN_WORKERS` | No | `2` | Worker processes inside the `app` container. |

---

## 5. Database Backup & Restore

- **Backup PostgreSQL (host helper or container):**
  ```bash
  # Using Docker Compose directly
  docker compose exec -T postgres pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --no-owner --no-privileges > backup.sql

  # Or using the helper script (reads DATABASE_URL, never prints passwords)
  python scripts/backup_db.py --output backups/recoveriq-prod.sql
  ```
- **Restore PostgreSQL:**
  ```bash
  python scripts/restore_db.py --input backups/recoveriq-prod.sql --confirm
  ```
- **Backup SQLite (dev/pilot):** `python scripts/backup_db.py --output backups/recoveriq.db` uses SQLite's online backup API.
- **Migration stamping for an existing pre-Alembic database:**
  1. Take a backup first.
  2. Stamp to the baseline schema matching your existing tables:
     ```bash
     cd backend && alembic stamp 0001_initial_schema
     ```
  3. Apply subsequent migrations safely:
     ```bash
     alembic upgrade head
     ```
- **Important:** Store backups encrypted at rest in restricted storage, and test restores regularly on an isolated database. Remember that backups alone cannot be decrypted without the matching `FIELD_ENCRYPTION_KEY`.

---

## 6. Key Management & Rotation

- Store secrets in your bank's secret manager (Vault, AWS Secrets Manager, Azure Key Vault) and inject them at runtime as environment variables. **Never** bake `.env` or keys into Docker images or commit them to git.
- **Rotating `FIELD_ENCRYPTION_KEY` (zero downtime with `MultiFernet`):**
  1. Generate a new Fernet key (`<new_key>`).
  2. Set `FIELD_ENCRYPTION_KEY=<new_key>,<old_key>` (new key **first**).
  3. Restart API and worker containers (new writes use `<new_key>`; reads accept both).
  4. Preview and run re-encryption:
     ```bash
     docker compose exec app python migrate_encrypt_pii.py --dry-run --rotate
     docker compose exec app python migrate_encrypt_pii.py --rotate
     ```
  5. Remove `<old_key>` from `FIELD_ENCRYPTION_KEY` and restart.
- **Rotating `SECRET_KEY` / `GATEWAY_WEBHOOK_SECRET`:** Plan a short window — rotating `SECRET_KEY` immediately invalidates existing JWTs; rotating `GATEWAY_WEBHOOK_SECRET` must be coordinated with the payment gateway.
- **Rotating `BLIND_INDEX_KEY`:** Requires re-computing `borrowers.phone_hash` for all borrowers (briefly pausing intake during recomputation).

---

## 7. User & Role Setup

RecoverIQ uses 4 roles: `EXECUTIVE`, `L1_MANAGER`, `L2_MANAGER`, and `AGENT`. Borrowers have **no login** (one-time `/pay/{token}` link only).

- **Create real users (enforces 12+ char mixed password, rejects demo defaults, audits `USER_CREATED`):**
  ```bash
  docker compose exec app python scripts/create_user.py \
    --username priya.mehta \
    --full-name "Priya Mehta" \
    --role L1_MANAGER \
    --branch HQ --region West
  ```
  Supply the password interactively (hidden prompt) or via `RECOVERIQ_NEW_USER_PASSWORD`.
- **Disable demo accounts before going live (idempotent, audited `DEMO_USER_DISABLED`):**
  ```bash
  docker compose exec app python scripts/disable_demo_users.py --dry-run
  docker compose exec app python scripts/disable_demo_users.py
  ```
- **Organisation scoping:** Setting `--branch` and/or `--region` on an `L1_MANAGER` or `L2_MANAGER` restricts their Cases queue and Overview KPIs strictly to matching cases. Leave both blank for full hierarchy visibility.

---

## 8. Data Loading (CSV Intake)

Upload via the Manager Console (`/intake`) or `POST /cases/intake` (`.csv`, UTF-8, max 5 MB; optional `?auto_route=true`).

| Column | Required | Format / Validation | Notes |
| --- | --- | --- | --- |
| `account_number` | Yes | Non-empty string | Unique key (1 case per account). Stripped from all API responses. |
| `full_name` | Yes | Non-empty string | Plaintext for search/UI. |
| `phone` | Yes | 10-digit Indian mobile (optional `+91`) | Encrypted at rest (`enc:v1:`); `phone_hash` blind index stored. |
| `email` | Yes | Valid email or empty | Encrypted at rest when present. |
| `address` | Yes | Street text or empty | Encrypted at rest; API masks to city + pin code. |
| `city` / `state` | Yes | Non-empty string | Used for routing/sentiment views. |
| `pin_code` | Yes | Exactly 6 digits | Matches agent coverage and illustrative map coords. |
| `preferred_language` | Yes | `en`, `hi`, or `mr` | Defaults reminder and pay-page language. |
| `loan_amount` / `emi_amount` / `overdue_amount` | Yes | Non-negative decimal | Stored as `NUMERIC(14,2)`. |
| `missed_emis` / `dpd` / `broken_promises` | Yes | Non-negative integer | `broken_promises` never decreases on re-intake (`max`). |
| `last_payment_date` | Yes | `YYYY-MM-DD` or empty | Cannot be in the future. |
| `branch` | No | String (`<= 80` chars) | Organisational scoping & filter field. |
| `region` | No | String (`<= 80` chars) | Organisational scoping & filter field. |
| `portfolio_code` | No | String (`<= 64` chars) | Product/portfolio tag for filtering (e.g. `PL-2026`). |

- **Deduplication:** Re-uploading an existing `account_number` never creates a second case — it updates the loan account, preserves higher `broken_promises`, re-scores the case, and increments `updated` and `duplicates_blocked`.
- **Skipped rows:** Invalid rows do not fail the whole file; they appear in the response `skipped[]` list with row number, `masked_account`, and plain reason. Spreadsheet formula prefixes (`=`, `+`, `-`, `@`) are neutralized on CSV export.

---

## 9. Integration Points

- **OpenAPI specification:** Generated at [docs/openapi.json](openapi.json) (`python scripts/export_openapi.py`).
- **CSV intake via `curl`:**
  ```bash
  curl -X POST "https://collections.yourbank.example/api/cases/intake?auto_route=true" \
    -H "Authorization: Bearer $ACCESS_TOKEN" \
    -F "file=@daily_overdue.csv"
  ```
- **Signed payment webhook (`POST /webhooks/gateway`):**
  - Header: `X-Gateway-Signature: <hex HMAC-SHA256(GATEWAY_WEBHOOK_SECRET, raw_request_body)>` (optional `sha256=` prefix accepted; verified with constant-time `hmac.compare_digest`).
  - Idempotency: each initiated payment has a unique `gateway_reference` (created with an `Idempotency-Key` header during initiation); duplicate webhooks never double-post.
  - A case becomes `PAID` / `CLOSED` **only** when a `CONFIRMED` payment covers the due amount.
  - Example (Python):
    ```python
    import hashlib, hmac, json, urllib.request
    from datetime import datetime, timezone

    payload = json.dumps({
        "gateway_reference": "MOCK-GW-ABC123",
        "outcome": "SUCCESS",  # or "FAILED"
        "amount": "6500.00",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }, separators=(",", ":")).encode("utf-8")
    sig = hmac.new(WEBHOOK_SECRET.encode("utf-8"), payload, hashlib.sha256).hexdigest()
    req = urllib.request.Request(
        "https://collections.yourbank.example/api/webhooks/gateway",
        data=payload,
        headers={"Content-Type": "application/json", "X-Gateway-Signature": sig},
        method="POST",
    )
    urllib.request.urlopen(req, timeout=10)
    ```
- **Plugging a real payment gateway:** Disable mock routes (automatic when `ENVIRONMENT=production`), create payment orders inside `backend/app/services/payments.py` returning your gateway's checkout URL/reference, and translate your gateway's webhook callback signature/payload into `POST /webhooks/gateway` (keeping `idempotency_key` and amount checks intact).
- **Outbound SMS / WhatsApp / Email interface:** Implement the `NudgeProvider` protocol in `backend/app/services/nudges.py` (`send(channel, recipient, message, language)`) to call your bank's approved SMS gateway, WhatsApp Business API, or SMTP relay. All quiet-hours (default 8 PM–8 AM IST), weekly frequency cap, and `do_not_contact` checks run **before** the provider is invoked.

---

## 10. Health Checks, Security Summary & Honest Gaps

- **Health probes:** `GET /health` (liveness, no DB call) and `GET /ready` (verifies PostgreSQL + configured Redis; HTTP `503` when unhealthy).
- **Smoke test:** Run `python scripts/smoke_test.py --base-url https://collections.yourbank.example/api` (checks health, ready, login, CSV intake, webhook signature rejection, and optional signed webhook check without printing secrets).
- **Security controls already built:** Fernet/MultiFernet encryption of `phone`, `email`, `address`, and `borrower_notes.text`; `HMAC-SHA256` `phone_hash` blind index; identical masked API responses across roles; audited 30s phone reveal; SHA-256 hash-chained `audit_logs` serialized via PostgreSQL advisory locks; Redis sliding-window rate limits; non-root slim Docker images with zero embedded `.env`/keys; offline IndexedDB cleared on logout/idle/user switch.
- **What is MOCK today / NOT yet done for bank production:**
  - Payment gateway, SMS, WhatsApp, and email providers are **MOCK** only.
  - No enterprise SSO / SAML / OIDC integration yet (local JWT + PBKDF2-SHA256).
  - External penetration test, VAPT, and formal compliance audit have **not** been performed.
  - TLS termination, WAF, DDoS protection, log aggregation (SIEM), and automated encrypted off-site DB backups must be provided by your bank infrastructure.
  - Hindi/Marathi UI translations and starter sentiment lexicon are AI-drafted and require native-speaker/legal sign-off.

---

## 11. Pilot to Multi-Region Rollout Checklist

- [ ] Complete bank Infosec review, VAPT/penetration test, and legal sign-off on templates (`en`/`hi`/`mr`).
- [ ] Replace mock `NudgeProvider` and payment gateway adapter; test idempotency, partial payments, and refund reconciliation.
- [ ] Provision managed PostgreSQL (Multi-AZ + automated PITR backups) and managed Redis (TLS + auth).
- [ ] Move all secrets to KMS/Vault; verify `ENVIRONMENT=production` and `SEED_DEMO_DATA=false`.
- [ ] Disable demo users (`disable_demo_users.py`) and create real admins/managers/agents with `branch`/`region`.
- [ ] Run a 1-branch pilot with `scripts/smoke_test.py`, monitor `/ready`, audit chain integrity (`/audit/verify`), and p95 latency.
- [ ] Scale horizontally: run multiple `app` replicas behind a load balancer (`ENABLE_IN_APP_SCHEDULER=false`), 1–2 `worker` replicas (lock-protected), and tune `DB_POOL_SIZE` so `replicas * workers * (pool_size + max_overflow) < postgres max_connections`.
- [ ] Roll out region by region, validating `branch`/`region` scoping and backup restore drills before full production cutover.
