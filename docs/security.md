# RecoverIQ Security & Privacy

> **Scope note:** This document describes controls implemented through Module P (including API masking, encryption at rest, audit verification, borrower opt-out, offline cache rules, strict sync token, Redis-backed distributed rate limiting, PostgreSQL advisory-lock audit serialization, security headers, production secret checks, Docker non-root images, and retention cleanup).

## 1. Role-Based API Masking
A single central policy function `apply_masking(role, data)` in `backend/app/utils/masking.py` runs across every borrower-returning router:
- **Phone:** `98XXXXX210` (first 2 and last 3 digits only; idempotent if already masked)
- **Email:** `a*****@domain` (first character + domain only)
- **Address:** `City, PIN` only (street address never returned)
- **Account number:** raw `account_number` is removed from ALL API responses (replaced by `masked_account` as `XXXX-1234` and `case_reference` as `CASE-0001`). Intake CSV still accepts `account_number` as input and uses it internally for uniqueness and deduplication.
- **Same mask for internal roles:** `AGENT`, `L2_MANAGER`, `L1_MANAGER`, and `EXECUTIVE` receive the same masked values, never more.
- **Public payment link (`/pay/:token`):** first name, amount due/paid, status, expiry, `do_not_contact` flag, and mock demo label only.

The sole exception is the audited phone reveal endpoint (`POST /cases/{id}/reveal-contact`): `AGENT` only, own assigned open case only, required reason (`CALL_BORROWER` or `VERIFY_IDENTITY`), 20 reveals per hour per agent (`429` afterwards), `Cache-Control: no-store`, phone number only (never email or address), and audited as `CONTACT_REVEALED` with IDs and reason code only (never the number). On the frontend, the number displays for 30 seconds with a `tel:` link in React memory only (never `localStorage`, `sessionStorage`, `IndexedDB`, or the URL).

## 2. Encryption at Rest (`Fernet` / `MultiFernet`)
Implemented in `backend/app/core/encryption.py` using the `cryptography` library and a SQLAlchemy `TypeDecorator` (`EncryptedString`), storing values with the `enc:v1:` prefix.

### What is encrypted
- `borrowers.phone`
- `borrowers.email`
- `borrowers.address`

### What is NOT encrypted (plain text, honest disclosure)
- `borrowers.full_name` (needed for case search and UI display)
- `borrowers.city`, `borrowers.state`, `borrowers.pin_code` (needed for routing, allocation, and map lookups)
- `borrowers.preferred_language`
- `loan_accounts.account_number` (needed for unique constraint and last-4 search; stripped from all API responses)
- Financial figures, dates, statuses, case/visit notes, and `agent_locations` coordinates

### Blind index for deduplication
Because Fernet uses a random IV per encryption, ciphertext cannot be matched in SQL `WHERE` clauses. `borrowers.phone_hash` stores `HMAC-SHA256(BLIND_INDEX_KEY, normalized_phone)` (indexed). Intake upserts match on `phone_hash` plus case-insensitive `full_name`.

### Where keys live
- Local development: gitignored root `.env` (`FIELD_ENCRYPTION_KEY`, `BLIND_INDEX_KEY`).
- Template only: `.env.example` documents variable names and generation commands, never real keys.
- Startup guards (`backend/app/core/config.py`):
  - Example placeholder values are rejected in every environment.
  - `ENVIRONMENT=production` refuses to start without valid `FIELD_ENCRYPTION_KEY` (valid Fernet key) and `BLIND_INDEX_KEY` (16+ chars), plus `GATEWAY_WEBHOOK_SECRET`.
  - Wrong or corrupted keys raise `EncryptionError` cleanly instead of silently returning garbage.

### Generating keys
```powershell
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
python -c "import secrets; print(secrets.token_hex(32))"
```

### Rotating `FIELD_ENCRYPTION_KEY` (`MultiFernet`)
1. Generate a new Fernet key (`<new_key>`).
2. Set `FIELD_ENCRYPTION_KEY=<new_key>,<old_key>` in `.env` (comma-separated, **new key first**).
3. Restart/stop writers and run the idempotent rotation migration:
   ```powershell
   python backend/migrate_encrypt_pii.py --dry-run --rotate
   python backend/migrate_encrypt_pii.py --rotate
   ```
4. Once `rotated` confirms all rows were re-encrypted with `<new_key>`, remove `<old_key>` from `FIELD_ENCRYPTION_KEY` and restart the app.

### Initial migration (existing plaintext DB)
Always back up the database first (for example `backend/recoveriq.pre-9a.db`, gitignored) and stop dev servers while migrating:
```powershell
python backend/migrate_encrypt_pii.py --dry-run
python backend/migrate_encrypt_pii.py
python backend/migrate_encrypt_pii.py  # safe to run twice; reports already_encrypted
```

### What encryption at rest does NOT protect against
- **A running server with the keys:** If an attacker compromises the live application process or `.env`/secret store, they can read plaintext through the app or decrypt ciphertext directly.
- **Plaintext columns listed above** (`full_name`, `city`, `state`, `pin_code`, `account_number`, notes).
- **Backup files taken before migration** (such as `backend/recoveriq.pre-9a.db`), which must be protected or securely deleted once verified.
- **Application-level abuse** by an authorized account (mitigated separately by RBAC, team scoping, masking, reveal rate limit, and audit logging).

## 3. Append-Only Hash-Chained Audit Trail
- All audit entries are written solely through `log_action()` in `backend/app/services/audit.py`.
- Each row stores `prev_hash` and `hash` (`SHA-256` over canonical JSON including `prev_hash`).
- Sensitive keys (`password`, `secret`, `token`, `jwt`, etc.) are recursively redacted; freeform `contact-preference` reasons scrub phone numbers and email addresses before persisting.
- `GET /audit` (`L2_MANAGER`, `L1_MANAGER`, `EXECUTIVE`) is read-only and team-scoped (`EXECUTIVE` sees all). `GET /audit/verify` and `GET /audit/export.csv` require `L1_MANAGER` or `EXECUTIVE`. No `POST`/`PUT`/`PATCH`/`DELETE` endpoint exists on `/audit`.
- `scripts/tamper_demo.py` demonstrates tamper detection on a **temporary copy** of the SQLite DB, refuses to run in production, and deletes the copy afterwards.

## 4. Borrower Opt-Out (`do_not_contact`)
- Borrowers can click **Stop reminder messages** on `/pay/:token` (`POST /pay/{token}/opt-out`). Only valid, unused, unexpired tokens on open cases succeed; invalid tokens return the same generic `404` as `GET /pay/{token}`.
- Opt-out sets `borrowers.do_not_contact = true`, `do_not_contact_at`, and `do_not_contact_source = 'BORROWER_LINK'`, and audits `BORROWER_OPTED_OUT` with IDs only.
- Digital nudges and reminders skip opted-out borrowers and store a `SKIPPED` `ContactAttempt` with reason `DO_NOT_CONTACT`.
- Opt-out stops digital reminder messages only: the debt balance is unchanged, the payment link remains payable, and field visits remain possible (agents see `"Borrower asked to stop reminder messages"` on the case detail screen).
- Managers (`L2_MANAGER`, `L1_MANAGER`, `EXECUTIVE`) can set or clear the flag with a required reason via `POST /cases/{id}/contact-preference` (audited as `CONTACT_PREFERENCE_CHANGED`). Agents cannot clear it (`403`).

## Borrower notes encryption, no audio storage, and speech service caveat (Module 10)
- **Encryption at rest:** `borrower_notes.text` uses the same `EncryptedString` (`Fernet` / `MultiFernet`, `enc:v1:` prefix) `TypeDecorator` as `borrowers.phone`, `email`, and `address`. Raw SQL inspection shows ciphertext only.
- **Zero note text in audit logs or application logs:** `NOTE_CAPTURED` writes IDs, `language`, `source`, and `sentiment` label only; `NOTE_SENTIMENT_OVERRIDDEN` writes IDs, original/previous/new label, and a phone/email-scrubbed manager reason. Neither event ever writes note text or matched keywords (`sentiment_matches`).
- **Role & team isolation:** `POST /cases/{id}/notes` is restricted to the assigned `AGENT`. `GET /cases/{id}/notes` is restricted to that case's agent and managers in scope (`can_view_case`); other agents and other teams get `403`. Both routes return `Cache-Control: no-store`.
- **No audio recording or storage:** RecoverIQ never records, uploads, or stores audio clips (`MediaRecorder` is never used). Voice input runs solely through the browser's built-in `SpeechRecognition` / `webkitSpeechRecognition` API, places the transcript in an editable textarea, and submits only the text the agent explicitly confirms.
- **Browser vendor speech service caveat:** In Chrome or Edge, the browser's `SpeechRecognition` implementation may stream speech audio to Google's or Microsoft's speech service over the internet while listening. Browsers without that API (for example Brave or Firefox) or with microphone permission denied show `"Voice input is not available in this browser. Type the note instead."` while typing stays fully functional.
- **Sentiment privacy floor & starter lexicon disclaimer:** `GET /dashboard/sentiment` hides any state or city group with fewer than `sentiment_min_notes` (default `3`) notes and returns `"Not enough notes to show (privacy minimum)"` with zero counts, shares, scores, or map coordinates. `level=case` exposes first name and masked `CASE-XXXX` only, never note text. The lexicon (`backend/app/data/sentiment_lexicon.json`) is a starter lexicon drafted for demo, to be reviewed by native speakers before real use; sentiment is a transparent rule-based label, not a verdict about a person.

## 5. Offline Device Cache & Sync Controls (Module 5B)
- **What is cached in IndexedDB (`recoveriq-offline-v1`, agent only):**
  - `worklist`: masked worklist items and summary counts for the logged-in agent only.
  - `cases`: masked case details the agent explicitly opened, with `notes` filtered strictly to `note.agent_id === current_user.id` (notes authored by other agents are never cached), raw `/pay/<token>` URLs redacted, and sensitive keys stripped.
  - `outbox` & `sync_log`: pending/rejected queued `VISIT`, `CALL`, `NOTE`, and `PROMISE` payloads (with UUID `client_action_id` and `captured_at`) and non-PII confirmation summaries.
- **What is NEVER cached in IndexedDB or the Service Worker:**
  - Revealed full phone numbers (memory-only for 30 seconds).
  - JWT access tokens or passwords (token stays in `sessionStorage` only).
  - Notes belonging to other agents.
  - Payments, payment links/tokens, disputes, or shift live GPS pings.
  - Any API response in the Service Worker (`frontend/public/sw.js` caches static app-shell assets only and bypasses cross-origin requests, `Authorization` headers, and all API prefixes).
- **When offline data is cleared:**
  - **Manual logout:** Warns the agent if pending/rejected items exist (allowing Cancel); confirming clears **all 4 stores** (`worklist`, `cases`, `outbox`, `sync_log`) and `sessionStorage`.
  - **Idle auto-logout (15 min):** Automatically clears **all 4 stores** and `sessionStorage` (idle warning modal notifies the agent when unsynced items exist).
  - **Different user logs in:** `ensureOwnerOrClear(newUser.id)` wipes the entire IndexedDB immediately if any record belongs to another user.
  - **Expired JWT (`401`) while syncing or calling API:** Immediately clears borrower caches (`worklist`, `cases`) and `sessionStorage` while keeping `owner_user_id`-scoped `outbox` items so the **same** agent can sign back in and sync without data loss.
- **Server-side protections on `POST /sync/batch`:** `AGENT` role required (`403` otherwise), 50-item max (`422`), 256 KB body limit (`413`), strict JSON parser rejecting `NaN`/`Infinity` (`400`), per-item allowlisted action types and payload keys (no `PAYMENT`/`DISPUTE`/`status` overrides), cross-agent `client_action_id` probes return `REJECTED` without leaking data, server UTC stays audit truth, and `SYNC_BATCH_APPLIED` audits counts only.

## 6. Sync Token, Rate Limiting, Security Headers & Retention (Module 9B)
- **Strict agent-only `sync_token`:** Normal `access_token` stays at `15` minutes (`token_use="access"`). Agents also receive an `8`-hour `sync_token` (`SYNC_TOKEN_HOURS=8`, `token_use="sync"`, `scope="sync:batch"`). Unlike allowing a long-lived token on `/auth/refresh` (which would effectively mint an 8-hour full session if stolen), `sync_token` is **rejected (`401`) on `/auth/refresh` and every other endpoint** except `POST /sync/batch` and `POST /auth/logout` (self-revocation only).
  - **Storage & trade-offs:** Held in React memory plus a non-extractable Web Crypto `AES-GCM` encrypted `meta` store in IndexedDB (`DB_VERSION = 2`); never written to `localStorage` or `sessionStorage`. Cleared and server-revoked on logout, idle auto-logout (including reload-after-idle), expiry, and user switch. Honest limitation: AES-GCM protects against casual DevTools/plaintext inspection, not active same-origin XSS, and online reads after 15 minutes still require signing in again.
- **Proxy-aware rate limiting (`backend/app/core/rate_limit.py`):** Sliding-window limiter backed by **Redis** (atomic Lua script) when `REDIS_URL` is configured, falling back gracefully to the thread-safe in-memory limiter if Redis is unset or unreachable. Covers `/auth/login`, `/auth/refresh`, `/pay/{token}/*`, `/learning/*` write routes, and override endpoints (`429` + `Retry-After`). `X-Forwarded-For` / `X-Real-IP` are ignored unless `TRUST_PROXY_HEADERS=true` (reads right-to-left using `TRUSTED_PROXY_COUNT`).
- **Cross-instance audit chain & worker locking (`backend/app/core/locks.py`):** `log_action()` acquires a PostgreSQL transaction-scoped advisory lock (`pg_advisory_xact_lock`) or per-DB process `RLock` on SQLite until transaction end, preventing hash-chain forks across concurrent threads, workers, and replicas. Periodic jobs in `python -m app.worker` use Redis `NX EX` locks (with owner-token Lua release) or PostgreSQL advisory locks.
- **Public-only caching (`backend/app/core/cache.py`):** Optional Redis cache is used strictly for read-only, role-independent reference data (`pincode_coords.csv`). Never caches borrower PII, case lists, dashboards, tokens, or role-specific responses.
- **API security headers (`backend/app/main.py`):** Middleware sets `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, and `Referrer-Policy: strict-origin-when-cross-origin` on every response, plus `Cache-Control: no-store` on all authenticated JSON API prefixes (including `/learning`).
- **Eager production secret checks (`core/config.py`, `main.py`):** `lifespan` invokes `get_settings()` eagerly in production and refuses startup if `SECRET_KEY` is `< 32` chars, low-entropy (`< 6` distinct characters), matches a known weak value/placeholder, or matches `GATEWAY_WEBHOOK_SECRET` or `BLIND_INDEX_KEY`.
- **Override audit privacy & retention cleanup:** `SCORE_OVERRIDDEN`, `SCORE_OVERRIDE_REVOKED`, and `SCORE_OVERRIDE_EXPIRED` log IDs and numeric scores/delta/days **only** (never freeform reason text or borrower PII). The periodic lifespan job prunes expired/revoked score overrides, old `REJECTED` suggestions, and expired `revoked_tokens` past `learning_retention_days` (default `365`), while retaining `APPROVED` and `PENDING` suggestions for governance.
- **Fairness & non-automation:** `language`, `preferred_language`, `state`, `city`, `pin_code`, and protected attributes are strictly banned from scoring inputs (`test_scoring_fairness_rejects_protected_attributes`). `scoring_weight_*` and `scoring_model_version` are excluded from `PUT /config/settings` (`422`) so weights change only via reviewed suggestions.
