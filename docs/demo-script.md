# RecoverIQ Demo Script

> **Note:** All borrower records, contact attempts, payment links, gateway confirmations, and receipts in this demo are **MOCK / illustrative** only. No real SMS, WhatsApp, email, or money moves.

## Prerequisites
1. Backend running from project root:
   ```powershell
   python backend/init_db.py
   python backend/seed/seed_users.py
   uvicorn app.main:app --app-dir backend --reload
   ```
   Confirm `.env` has `ENVIRONMENT=development` (not `production`), `SECRET_KEY`, `GATEWAY_WEBHOOK_SECRET`, `PUBLIC_APP_URL=http://localhost:5173`, and `CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173`.
2. Frontend running in a second terminal:
   ```powershell
   cd frontend
   npm run dev
   ```
3. Seed and route `backend/seed/sample_cases.csv` (once):
   - Open `http://127.0.0.1:8000/docs`.
   - Call `POST /auth/login` as `l2manager` (or `exec`), copy `access_token`, click **Authorize**, and paste it.
   - Call `POST /cases/intake?auto_route=true` with `backend/seed/sample_cases.csv`.
   - Call `GET /cases?page=1&page_size=20` and note the case IDs for:
     - **Case A (Ramesh Patil, `DEMO-ACC-0001`)**: `FIELD` route, assigned to `agent1`, overdue `Rs 48,000`.
     - **Case B (Sneha Kulkarni, `DEMO-ACC-0002`)**: `DIGITAL` route, unassigned, score ~22, overdue `Rs 6,500`.

---

## Case B: Sneha (Digital nudge, quiet hours, payment link, receipt)

1. **Login as `l2manager` in `/docs`** (`http://127.0.0.1:8000/docs`):
   - `POST /auth/login` with `username: "l2manager"` and your demo password (`DEMO_SEED_PASSWORD`).
   - Click **Authorize** and paste `access_token`.
2. **Find Sneha's case ID**:
   - `GET /cases?pin_code=422001` and find `Sneha Kulkarni` (`DEMO-ACC-0002`, `channel: "DIGITAL"`). Let's call her ID `{sneha_id}`.
3. **Trigger a 9 PM IST nudge (expect quiet-hours block)**:
   - `POST /cases/{sneha_id}/nudges`
   - Body:
     ```json
     {
       "at": "2026-12-19T21:00:00+05:30"
     }
     ```
   - **Expected result:** `status: "BLOCKED_QUIET_HOURS"`, `payment_link: null`, readable reason mentioning `quiet hours (20:00-08:00 Asia/Kolkata); local time was 21:00.`. Nothing sent.
   - Confirm via `GET /cases/{sneha_id}/contact-attempts`.
4. **Trigger a 10 AM IST nudge (expect mock send + one-time payment link)**:
   - `POST /cases/{sneha_id}/nudges`
   - Body:
     ```json
     {
       "at": "2026-12-19T10:00:00+05:30"
     }
     ```
   - **Expected result:** `status: "SENT"`, `channel: "WHATSAPP"`, `is_mock: true`, and `payment_link: { id, token, url: "http://localhost:5173/pay/{token}", expires_at }`.
   - Copy `payment_link.url` (or `payment_link.token`).
5. **Open the public borrower payment page (no login required)**:
   - Visit `http://localhost:5173/pay/{token}` in a browser (resize to `390px` mobile width).
   - Verify it shows only Sneha's first name (`Sneha`), amount due (`₹6,500`), expiry date, and the visible banner **Demo payment, no real money**. No phone, email, street address, or account number is shown.
6. **Initiate and pay through the mock gateway**:
   - Click **Pay now (demo gateway)**. The page calls `POST /pay/{token}/initiate` with an `Idempotency-Key` and moves to **Waiting for confirmation** (account is NOT marked paid yet).
   - Click **Confirm (MOCK)**. This calls `POST /mock-gateway/pay` (`outcome: "SUCCESS"`), which signs the payload with HMAC-SHA256 (`GATEWAY_WEBHOOK_SECRET`) and dispatches a real POST to `/webhooks/gateway`.
   - (Optional) To show failure recovery first, click **Fail (MOCK)**, see **Payment failed**, then click **Try again**.
7. **Verify confirmation, receipt, and closed case**:
   - After polling receives `CONFIRMED`, the page displays **Payment confirmed** with a **MOCK RECEIPT** showing receipt number, masked account (`XXXX-0002`), amount (`₹6,500`), and confirmation timestamp.
   - Back in `/docs`:
     - `GET /cases/{sneha_id}` shows `status: "PAID"`, `amount_due: "0.00"`, `payment_summary: "PAID"`.
     - `GET /pay/{token}` now returns `404` with generic `"Link not valid."` (token marked `used_at`).
     - `GET /pay/{token}/receipt` still returns the `MOCK` receipt.
     - `GET /cases/{sneha_id}/contact-attempts` includes `BLOCKED_QUIET_HOURS`, the `SENT` reminder, and the `MOCK RECEIPT` notification.
8. **Verify the hash-chained audit trail** (from project root):
   ```powershell
   python -c "import sys; sys.path.insert(0, 'backend'); from app.core.database import SessionLocal; from app.services.audit import verify_audit_chain; from app.models import AuditLog; db = SessionLocal(); print('chain_ok:', verify_audit_chain(db)); print('actions:', [r.action for r in db.query(AuditLog).order_by(AuditLog.id.asc()).all()])"
   ```
   Confirm `chain_ok: (True, None)` and actions include `NUDGE_BLOCKED`, `PAYMENT_LINK_CREATED`, `NUDGE_SENT`, `PAYMENT_INITIATED`, `PAYMENT_CONFIRMED`, and `RECEIPT_ISSUED`.

---

## Case A: Ramesh (On-spot payment by field agent)

1. **Login as `agent1` in the frontend** (`http://localhost:5173/login`).
2. **Open Ramesh Patil's case** (`DEMO-ACC-0001`, Pune `411030`, overdue `₹48,000`).
   - Confirm Step 0b masking: email displays as `r*****@demo.invalid` and area displays as `Pune, 411030` (no street).
3. **Collect on-spot payment**:
   - Scroll to **Collect payment**. The amount defaults to `48000` (edit to a smaller amount like `10000` if demonstrating partial payment).
   - Tap **Collect payment**. The button disables while initiating and sends a unique `Idempotency-Key` header.
   - Verify the screen shows **Waiting for confirmation** and the top case status chip is **still** `Assigned` / `In progress` (NOT `Paid`).
4. **Confirm via mock gateway**:
   - Tap **Confirm (MOCK)** (calls `POST /mock-gateway/pay`, which posts a signed webhook to `POST /webhooks/gateway`).
   - Wait for status polling to receive `CONFIRMED`.
   - Confirm the status chip updates to **Paid** (or stays open with reduced balance if partial), the **Payment receipt** displays masked account `XXXX-0001` with the `MOCK RECEIPT` label, and the **Contact history** section refreshes to show the mock receipt SMS entry.
5. **(Optional) Verify in `/docs`**:
   - Calling `GET /payments/{payment_id}/receipt` as `agent1` or `l2manager` succeeds; calling it as `agent2` returns `403`.
