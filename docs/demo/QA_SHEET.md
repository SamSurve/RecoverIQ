# RecoverIQ — Judge Q&A Sheet (Honest, Grounded)

Every answer below reflects the real codebase and docs in this repository. Items marked **[Not built yet]** state the honest gap and realistic roadmap.

## Payments, Idempotency & Webhooks

**1. How do you prevent duplicate payments if an agent double-taps or a webhook arrives twice?**
Every initiated payment requires/uses an `Idempotency-Key` header (`POST /cases/{id}/payments` requires it -> `400` if missing; `/pay/{token}/initiate` accepts it). Each payment gets a unique `gateway_reference`. When `POST /webhooks/gateway` receives a duplicate `CONFIRMED` event for the same reference, it returns `200`, skips re-posting, and audits `DUPLICATE_WEBHOOK_IGNORED`. Proven in `backend/tests/test_nudges_payments.py`.

**2. Why is a case marked `PAID` or `CLOSED` only after gateway confirmation, not when the agent taps Collect?**
Because an agent tap or borrower click is only intent (`INITIATED`). `mark_case_paid_or_closed()` in `backend/app/models/cases.py` enforces that a case transitions to `PAID` or `CLOSED` only when a `CONFIRMED` payment row exists, triggered by an HMAC-SHA256-verified webhook (`X-Gateway-Signature`). Unconfirmed payments never settle a case or raise collection KPIs.

**3. What if a borrower makes a partial payment?**
`amount_paid` and `amount_due` are derived dynamically from `SUM(CONFIRMED payments)` against `loan_accounts.overdue_amount`. A partial `CONFIRMED` payment reduces `amount_due`, leaves the case open, and keeps the payment link usable for the remainder.

**4. What happens if a webhook payload amount does not match the initiated payment?**
`process_gateway_webhook()` checks amount equality inside the same transaction, rejects mismatches with HTTP `400`, leaves the case untouched, and audits `WEBHOOK_REJECTED`.

**5. Is the payment gateway real?**
**No — it is a MOCK.** `POST /mock-gateway/pay` (disabled with `404` when `ENVIRONMENT=production`) signs a JSON payload with `GATEWAY_WEBHOOK_SECRET` and dispatches an actual ASGI `POST /webhooks/gateway` request so signature verification, idempotency, receipts, and audit logging all run the real code path. Real Razorpay/PayU/UPI gateway integration is **[Not built yet]** (roadmap: swap checkout order creation in `services/payments.py` and translate gateway webhook callbacks).

## Audit, Compliance & Fair Practice

**6. How does the hash-chained audit trail work, and can someone tamper with it?**
Every action calls `log_action()` in `backend/app/services/audit.py`. Each row computes `SHA-256` over `prev_hash` plus canonical sorted JSON (`actor_id`, `actor_role`, `action`, `entity_type`, `entity_id`, `details`, `created_at`). `GET /audit/verify` recomputes the entire chain (`L1_MANAGER`/`EXECUTIVE` only). Under PostgreSQL, `pg_advisory_xact_lock` serializes concurrent appends so multi-worker replicas cannot fork the chain. Verified across `4,278` rows under concurrent load (`docs/load-test.md`). `scripts/tamper_demo.py` proves altering row 1 in a copy breaks verification.
*Honest caveat:* a database superuser who rewrites *every* row hash from row 1 onward without external hash anchoring could forge a chain — periodic external anchoring/WORM export is **[Not built yet]** (roadmap).

**7. Are there any edit or delete buttons or endpoints for audit logs?**
No. `backend/app/routers/audit.py` exposes only `GET /audit`, `GET /audit/verify`, and `GET /audit/export.csv` (no `POST`, `PUT`, `PATCH`, or `DELETE`).

**8. How do quiet hours and frequency caps work across timezones?**
`backend/app/services/nudges.py` evaluates quiet hours (default `20:00`–`08:00`) in the configured timezone (`Asia/Kolkata` via stdlib `zoneinfo`). The weekly frequency cap (default `3`) counts all `SENT` attempts in the trailing 7 days. Violations store `BLOCKED_QUIET_HOURS` or `BLOCKED_FREQUENCY_CAP` in `contact_attempts` and audit `NUDGE_BLOCKED`. The demo `at` time override returns `403` in production.

**9. What happens if a borrower says "stop messaging me"?**
`/pay/:token` includes a one-click **Stop reminder messages** button (`POST /pay/{token}/opt-out`). It sets `borrowers.do_not_contact=true` (`BORROWER_LINK`), causing digital nudges to store `SKIPPED / DO_NOT_CONTACT`. It does not erase the loan balance, block payment via the link, or cancel field follow-up. Managers can set/clear it with a scrubbed reason (`POST /cases/{id}/contact-preference`); agents get `403`.

**10. What prevents harassment, abusive language, or illegal scoring bias?**
All templates live in one fair-practice JSON file (`backend/app/data/nudge_templates.json`) with neutral tone and `STOP` opt-out. Scoring rejects protected attributes and proxies (`language`, `preferred_language`, `state`, `city`, `pin_code`, `religion`, `caste`, `gender`, etc.) via `FORBIDDEN_SCORING_INPUTS` in `backend/app/services/scoring.py`, enforced by `test_scoring_fairness_rejects_protected_attributes`.
*Honest caveat:* automated statistical disparate-impact monitoring across post-hoc outcomes is **[Not built yet]**.

## Privacy, Encryption & Access Control

**11. What personal data is masked, and who can see full phone numbers?**
A central `apply_masking(role, data)` policy in `backend/app/utils/masking.py` masks phone (`98XXXXX210`), email (`a*****@domain`), address (city + pin only), and strips raw `account_number` (exposing `masked_account` as `XXXX-1234`) identically across all internal roles. Only an assigned `AGENT` on an open case can call `POST /cases/{id}/reveal-contact` (`20/hr` cap, required reason, `Cache-Control: no-store`, 30-second memory-only display, audited as `CONTACT_REVEALED` without the phone number).

**12. What is encrypted at rest, and what is NOT encrypted?**
Encrypted with `Fernet` / `MultiFernet` (`enc:v1:` prefix) using `cryptography`: `borrowers.phone`, `borrowers.email`, `borrowers.address`, and `borrower_notes.text`. Deduplication uses an `HMAC-SHA256` blind index (`borrowers.phone_hash`).
*Not encrypted (honest disclosure):* `borrowers.full_name` (search/UI), `city`/`state`/`pin_code` (routing/map), `preferred_language`, `loan_accounts.account_number` (uniqueness/last-4 search, stripped from API responses), financial numbers, dates, statuses, visit notes, and `agent_locations` coordinates.

**13. Where do encryption keys live, and can you rotate them?**
In `.env` (or bank Vault/KMS injected as env vars in production); never committed to git. Production startup refuses missing, weak, placeholder, or reused keys. `FIELD_ENCRYPTION_KEY` supports comma-separated `new,old` `MultiFernet` rotation via `python backend/migrate_encrypt_pii.py --rotate`.

**14. Is live agent GPS tracking intrusive?**
No — it is shift-consented only. Pings are rejected (`409`) outside an active shift (`Start shift` / `End shift`). Tracking pauses when the tab is hidden and stops on End shift, logout, and 15-minute idle logout. Coordinates are **never** written to `audit_logs`, and pings are pruned after `location_retention_days` (default `7` days).

**15. Are borrower voice recordings stored?**
No. RecoverIQ never records, uploads, or stores audio (`MediaRecorder` is never used). Voice capture uses the browser's built-in `SpeechRecognition` API and saves only the confirmed transcript text (encrypted at rest). *Honest caveat:* Chrome/Edge may stream audio to Google/Microsoft's speech servers while listening, and unsupported browsers fall back to typing.

## Scoring, Learning Loop & AI Claims

**16. Why rule-based scoring instead of a trained machine learning model?**
Two honest reasons: (1) we have **no real bank historical recovery dataset** in a hackathon, so claiming an ML accuracy score would be fabricated, and (2) lenders and regulators require **explainable reasons** for why an account was prioritized. Our `rules-v1` scoring sums five auditable factors (`dpd` 35, `missed_emis` 20, `overdue_amount` 15, `broken_promises` 15, `days_since_last_payment` 15) and shows every point contribution. A trained ML model is **[Not built yet]** (roadmap once a bank supplies consented historical outcomes and fairness validation).

**17. How does the learning loop work if there is no ML model?**
`/learning` computes 7 deterministic confirmed-outcome buckets (`PAID_IN_FULL`, `PARTIAL_PAID`, `PROMISE_KEPT`, `PROMISE_BROKEN`, `NO_CONTACT`, `DISPUTED`, `STILL_OPEN`). Below `learning_min_cases` (default `20`), it honestly shows **Not enough data yet**. Above that threshold, it proposes `±20%` capped adjustments to individual factor weights where high-vs-low exposure bad rates differ by `>= 15` percentage points. Nothing changes automatically: an `L1_MANAGER` or `EXECUTIVE` must approve with a note, bumping `rules-v1` -> `rules-v2`, and explicitly run **Rescore open cases**.

**18. Does the app claim any accuracy % or recovery-lift %?**
No. Zero accuracy %, uplift %, or customer counts are claimed anywhere. All demo data and unit costs (`₹250` visit, `₹2` nudge, `₹15` call) are labelled **illustrative**.

## Offline Sync, Languages & Tech

**19. How is offline sync kept safe on a shared or stolen phone?**
The production service worker (`frontend/public/sw.js`) caches **static app-shell assets only** — never API responses. IndexedDB caches masked case data only (no revealed phone, no payment links, no other agents' notes). Actions (`VISIT`, `CALL`, `NOTE`, `PROMISE` only — never payments, disputes, or phone reveal) get UUIDv4 `client_action_id` and sync idempotently via `POST /sync/batch` (max 50 items, 256 KB, strict JSON). Logout and 15-minute idle auto-logout wipe all stores and revoke the `8`-hour `sync_token` (which is rejected on `/auth/refresh` and every route except `/sync/batch` and `/auth/logout`).

**20. Are the Hindi and Marathi translations production-ready?**
**No — they are AI-drafted for demo.** Both `frontend/src/i18n/hi.json`, `mr.json`, `backend/app/data/nudge_templates.json`, and `backend/app/data/sentiment_lexicon.json` carry draft notices and require review by native speakers and legal/compliance teams before real customer use.

**21. How do you know the translations are complete?**
`npm --prefix frontend run i18n:check` verifies exact key parity across `en`, `hi`, and `mr` (no missing or extra keys) and scans for residual hardcoded JSX text nodes. (Actual count is verified in `docs/FINAL_REPORT.md`.)

**22. Is the leaderboard fabricated or gamified with fake benchmarks?**
No. `GET /dashboard/agents` queries real `CONFIRMED` payments, visits, calls, and promises for visible agents. Idle agents show zero (`No ranking yet` on `/agent/progress`).

## Integration, Scale, Cost & Pilot

**23. What is mock vs real right now?**
- **Real working code:** PostgreSQL + Alembic migrations, Redis rate limits/locks/public cache, Docker Compose (5 services, non-root), JWT + RBAC + lockout, Fernet encryption + blind index, masking, hash-chained audit, CSV intake + dedup, scoring, routing/allocation, offline IndexedDB + SW sync, promise/escalation engine, HMAC webhook verifier, `en`/`hi`/`mr` UI layer, sentiment rule scorer.
- **Mock today:** Payment gateway checkout, WhatsApp/SMS/email sending, borrower/loan datasets, pin-code centroids (`backend/seed/pincode_coords.csv`), and cost-per-recovery unit costs.
- **Not built yet:** Enterprise SSO (SAML/OIDC), real payment gateway / UPI adapter, road-network route optimization (traffic/OSRM/address geocoding — only basic straight-line pin-code ordering exists), trained ML model, native mobile app (Capacitor/React Native), external KMS/HSM, WORM audit anchoring, automated CI/CD, WAF, and VAPT/penetration test.

**24. How does it plug into a bank's existing systems?**
Three documented seams (`docs/BANK_ONBOARDING.md` + `docs/openapi.json`): (1) daily CSV intake via `/cases/intake` (optional `branch`, `region`, `portfolio_code`), (2) `NudgeProvider` interface in `backend/app/services/nudges.py` for the bank's approved SMS/WhatsApp/email gateways, and (3) `POST /webhooks/gateway` HMAC-SHA256 webhook contract for the bank's payment gateway.

**25. How does it scale beyond a laptop?**
Horizontally stateless FastAPI `app` replicas behind TLS/load balancer (`ENABLE_IN_APP_SCHEDULER=false`), 1–2 separate `worker` replicas coordinated via Redis/PG locks, managed Multi-AZ PostgreSQL (`DB_POOL_SIZE` tuned), and managed Redis for rate limits/locks/public cache. On a Windows laptop Docker stack (`docs/load-test.md`, 2 Uvicorn workers, `c=10`, 1,000 cases): `GET /cases` sustained `96.54 RPS` (p50 `99.74 ms`, `0.0%` errors) and `1,000`-case CSV intake took `7.99s` — **explicitly a laptop test, NOT a production benchmark**.

**26. What are the cost-per-recovery assumptions?**
`GET /dashboard/cost-per-recovery` computes `(visits × cost_per_visit + nudges_sent × cost_per_nudge + calls × cost_per_call) / confirmed_collected`. Defaults (`₹250` visit, `₹2` nudge, `₹15` call) are **illustrative placeholders**, editable by `L1_MANAGER`/`EXECUTIVE` in `/settings`, and return `null` when confirmed collections are zero.

**27. Where is route optimisation?**
**Basic suggested ordering is built; true road routing is [Not built yet].** Agents (`/agent/route`) and managers (`/map/trail?tab=route`) can view a deterministic **suggested** stop order using straight-line (haversine) distance between approximate pin-code centres (`backend/seed/pincode_coords.csv`), priority-weighted nearest neighbour + 2-opt, configurable risk/distance weights, a hard stop cap (`route_max_stops`, default `25`), exclusions (`PAID`, `CLOSED`, `DISPUTED`, future promises), and offline caching. It is **not** road routing or traffic aware and makes **no** fuel, time, or cost savings claims. Real road routing (e.g., OSRM or a maps API), street-level geocoding, traffic, and per-borrower time windows are on the roadmap (`docs/route-planning.md`).

**28. Does it support SSO or a native Android/iOS app?**
**[Not built yet].** Auth uses local JWT + PBKDF2-SHA256 (`600,000` iterations, 5-try lockout, 15-min idle timeout); SAML/OIDC SSO is on the roadmap. The frontend is an installable mobile-first PWA (`manifest.webmanifest` + service worker); a Capacitor native wrapper is optional roadmap work.

**29. What would a real bank pilot look like?**
Per `docs/BANK_ONBOARDING.md` §11: (1) Infosec review, VAPT, and native-speaker/legal sign-off on `en`/`hi`/`mr` templates; (2) plug in real SMS/WhatsApp and payment gateway adapters in staging; (3) provision managed PostgreSQL/Redis + Vault/KMS; (4) disable demo accounts (`scripts/disable_demo_users.py`) and create scoped branch/region users (`scripts/create_user.py`); (5) run a **1-branch pilot** monitoring `/ready`, `/audit/verify`, and p95 latency before region-by-region rollout.
