# RecoverIQ Security QA Checklist (Module 9A)

Use this manual checklist to verify Module 9A security and privacy controls end to end. All demo records and payments are **MOCK / illustrative**.

## 1. Encryption at Rest Check (Raw SQLite)
- [ ] Confirm `backend/recoveriq.pre-9a.db` exists as the pre-migration backup (gitignored).
- [ ] Run a read-only SQLite inspection on `backend/recoveriq.db`:
  ```powershell
  python -c "import sqlite3; c=sqlite3.connect('backend/recoveriq.db'); print(c.execute('SELECT id, full_name, substr(phone,1,16), substr(phone_hash,1,12), substr(email,1,16), substr(address,1,16) FROM borrowers LIMIT 3').fetchall())"
  ```
- [ ] Confirm `phone`, `email`, and `address` start with `enc:v1:` ciphertext (no plaintext digits, `@`, or street names).
- [ ] Confirm `phone_hash` is a 64-character hex string on every row.
- [ ] Confirm `python backend/migrate_encrypt_pii.py` run a second time reports `encrypted=0` and `already_encrypted=12` (idempotent).
- [ ] Confirm `.env` is ignored by `git status` and no real keys appear in `.env.example` or `git log -p`.

## 2. API-Level Masking & Authorization Check
- [ ] Sign in as `agent1` (`390px` mobile view) and inspect `GET /cases` and `GET /cases/{id}` network responses:
  - [ ] `phone` is `98XXXXX210`, `email` is `r*****@demo.invalid`, `address` is `Pune, 411030`.
  - [ ] `masked_account` is `XXXX-0001`; the raw `account_number` key is completely absent from JSON.
- [ ] Try reading a case assigned to `agent2` (or unassigned) as `agent1` -> expect HTTP `403`.
- [ ] Sign in as `l2manager`, `l1manager`, and `exec` and confirm `GET /cases`, `GET /cases/{id}`, `GET /escalations`, `GET /disputes`, and dashboard endpoints return the exact same masked fields and omit `account_number`.

## 3. Audited Phone Reveal (Agent)
- [ ] As `agent1`, open an assigned open case -> confirm phone starts masked (`98XXXXX210`).
- [ ] Click **Show phone number** -> confirm inline message `"This is logged."` and reason dropdown (`Call borrower` / `Verify identity`).
- [ ] Click **Confirm reveal** -> confirm:
  - [ ] Response has `Cache-Control: no-store`.
  - [ ] Full number renders as a `tel:` link with a 30-second countdown.
  - [ ] DevTools `Application` -> `localStorage`, `sessionStorage`, `IndexedDB`, and page URL do NOT contain the phone number.
  - [ ] After 30 seconds, the number hides back to `98XXXXX210`.
- [ ] As `l2manager`, open that case drawer -> confirm `"Contact revealed 1 time"` increments cleanly.
- [ ] Confirm the `CONTACT_REVEALED` row on `/audit` contains `agent_id`, `case_id`, and `reason` only — NO phone number.
- [ ] Confirm a `PAID`/`CLOSED` case refuses reveal (`409`), another agent's case returns `403`, and reveal #21 within 1 hour returns `429` with a clear message.

## 4. Audit Trail Screen & Tamper Demo
- [ ] As `agent1`, confirm `/audit` is inaccessible (`403` on API, redirected on UI).
- [ ] As `l2manager`, open `/audit` -> confirm read-only note `"Audit rows are append-only and hash-chained. This screen is read-only."`, team-scoped events only, filters and pagination work, and Verify/Export controls indicate L1/Executive access is required.
- [ ] As `l1manager` or `exec`, open `/audit`:
  - [ ] Click **Verify chain** -> green success banner with icon + text showing row count and check timestamp.
  - [ ] Click **Export CSV** -> downloaded CSV opens cleanly and contains zero phone numbers, emails, street addresses, or full account numbers.
- [ ] Run the tamper demo from the project root:
  ```powershell
  python scripts/tamper_demo.py
  ```
  - [ ] Confirm output prints `Baseline chain check on copy: ok=True`, modifies row `id=1` in the temporary copy only, and prints `TAMPER DETECTED: hash chain verification failed at row id=1!`.
  - [ ] Re-click **Verify chain** in the UI -> still green (real database untouched).

## 5. Borrower Opt-Out
- [ ] Send a digital nudge to Sneha at 10 AM IST (non-prod override) and open `/pay/:token`.
- [ ] Click **Stop reminder messages** -> confirm message `"You will not receive more reminder messages. Your loan balance is unchanged and you can still pay with this link."` appears and **Pay now** stays enabled.
- [ ] Trigger another nudge for Sneha -> confirm it returns `SKIPPED` with reason `DO_NOT_CONTACT`, appears in Contact history, and does NOT create a new payment link.
- [ ] Open Sneha's case as `l2manager` in the drawer -> confirm `Opted out (BORROWER_LINK)` appears. Try clearing it with a reason -> audited as `CONTACT_PREFERENCE_CHANGED`, status returns to `Allowed`.
- [ ] Verify an agent sees `"Borrower asked to stop reminder messages"` on an opted-out case and receives `403` on `POST /cases/{id}/contact-preference`.
- [ ] Complete payment on Sneha's link -> confirm payment succeeds and marks the case `PAID` via webhook (opt-out never blocked payment).
- [ ] Open an invalid token opt-out request (`POST /pay/invalid-token/opt-out`) -> confirm generic `404` (`"Link not valid."`).
