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

## Case A: Ramesh, the broken promise

1. **Login as `agent1` in the frontend** (`http://localhost:5173/login`) and open **Ramesh Patil** (`DEMO-ACC-0001`, Pune `411030`, overdue `₹48,000`, CSV `broken_promises: 1`, initial score `92`).
2. **Check in at location**:
   - Tap **Check in at location** (allow browser location), pick **Promise discussed**, and tap **Save check-in**.
   - Confirm the case status moves from `Assigned` to **In progress**.
3. **Record a promise-to-pay**:
   - Scroll to **Promise to pay**. Notice the amount defaults to `48000` (amount still due).
   - Pick a **Promised date** within the next 14 days (for example, `2026-12-22`), leave amount `48000`, add an optional note, and tap **Record promise**.
   - Confirm the top status chip changes to **Promise made** (with calendar icon + text) and the promise card shows **Open** (icon + text). Notice **Paid** is never shown.
4. **Simulate deadline + grace period passing as `l2manager` in `/docs`** (`http://127.0.0.1:8000/docs`):
   - Call `POST /auth/login` as `l2manager`, copy `access_token`, click **Authorize**, and paste it.
   - Call `POST /promises/check` with `at` set **after** the end of the promised date plus `promise_grace_hours` (24h). For a promised date of `2026-12-22` IST, end of day is `2026-12-23T00:00:00+05:30` and grace ends at `2026-12-24T00:00:00+05:30`:
     ```json
     {
       "at": "2026-12-24T01:00:00+05:30"
     }
     ```
   - **Expected result:** `broken: 1`, `escalations: [{ case_id, escalated_to_username: "l2manager", score_before: 92, score_after: 99, broken_promises: 2, case_status: "IN_PROGRESS", next_action: "ESCALATED_TO_MANAGER" }]`.
   - Call `POST /promises/check` a **second time** with the same `at` to verify idempotency (`checked: 0`, `broken: 0`, no second score row or escalation).
5. **Inspect the escalated case in `/docs`**:
   - `GET /escalations` shows Ramesh at the top with reason (`Broken promise: Rs 48,000.00 due 2026-12-22 not covered within the grace period.`) and `next_action: "ESCALATED_TO_MANAGER"`.
   - `GET /cases/{ramesh_id}` shows `status: "IN_PROGRESS"` (NOT `PAID`), `next_action: "ESCALATED_TO_MANAGER"`, `account.broken_promises: 2`, and two append-only entries in `score_history` (score rose from `92` to `99`).
   - (Optional) Call `POST /escalations/{ramesh_id}/acknowledge` with `{ "next_action": "RE-VISIT", "note": "Senior agent follow-up within 48 hours" }`. Payment status and case settlement remain unchanged.
6. **Refresh Ramesh's case in the `agent1` UI**:
   - Confirm the top chips show **In progress** and **Escalated** (icon + text), the promise card shows **Broken** (icon + text) with the manager next action, and **Case timeline** lists both `Promise: Promise recorded` and `Promise: Promise broken & escalated`.
7. **Verify the hash-chained audit rows** (from project root):
   ```powershell
   python -c "import sys; sys.path.insert(0, 'backend'); from app.core.database import SessionLocal; from app.services.audit import verify_audit_chain; from app.models import AuditLog; db = SessionLocal(); print('chain_ok:', verify_audit_chain(db)); print('actions:', [r.action for r in db.query(AuditLog).order_by(AuditLog.id.asc()).all()])"
   ```
   Confirm `chain_ok: (True, None)` and actions include `PROMISE_CREATED`, `PROMISE_BROKEN`, and `PROMISE_ESCALATED` (plus `ESCALATION_ACKNOWLEDGED` if acknowledged), with no borrower personal data in `details`.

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

---

## Manager flow without Swagger

Use this walkthrough to run the entire manager workflow in the browser at `http://localhost:5173`:

1. **Login as `l2manager`**:
   - Open `http://localhost:5173/login`, sign in as `l2manager` (or click the dev-only `l2manager` button).
   - You land directly on **Cases** (`/cases`) inside the laptop operations console. Notice the top bar displays `L2 Manager Demo`, `L2 manager`, and `Log out`, and **Settings** shows `Read only` in the sidebar.
2. **Upload the CSV on Intake**:
   - Open **Intake** (`/intake`).
   - Drag and drop `backend/seed/sample_cases.csv` (or click **Choose CSV file**).
   - Leave **Allocate automatically after upload** off (so you can trigger allocation manually next) and click **Upload CSV**.
   - Review the summary (`created`, `updated`, `duplicates blocked`, `skipped rows`) and the masked skipped-rows table (with **Download skipped CSV**).
3. **Run allocation**:
   - Open **Allocation** (`/allocation`).
   - Click **Run allocation**, review the confirmation modal, and click **Confirm run allocation**.
   - Check the result summary (`Routed to field`, `Routed to digital`, `Allocated`, `Unassigned`) and verify the **Agent workload** table shows open counts against capacity with bar indicators and DPD bucket counts.
   - *(Optional)* Click **Send nudges now** (with dev-only **Demo time override** set to `2026-12-19T21:00:00+05:30`) to demonstrate quiet-hours blocking without Swagger.
4. **Open Ramesh in the masked case drawer**:
   - Open **Cases** (`/cases`).
   - Type `Ramesh` in the search box and click **Apply**.
   - Click Ramesh's `CASE-0001` row (or focus and press Enter).
   - Confirm the slide-over drawer displays masked data only (`CASE-0001`, `XXXX-0001`, `Ramesh`, `98XXXXX210`, `r*****@demo.invalid`, city/state/pin only — no street address or full account number), plus risk score reasons, score history, promises, contact history, and the merged timeline.
5. **Acknowledge Ramesh's escalation**:
   - After breaking Ramesh's promise (see **Case A: Ramesh, the broken promise** above), open **Escalations** (`/escalations`).
   - Confirm Ramesh's row shows the broken promise date, reason, score change (for example, `92 to 99`), escalated owner, and age.
   - Click **Acknowledge**, choose `RE-VISIT`, enter a short note (for example, `Senior agent follow-up within 48 hours`), and click **Confirm acknowledgement**.
   - Verify the row immediately updates to show who acknowledged and when, and that the case status is NOT marked `Paid` or `Closed`.

---

## Live map and dashboards

1. *(Optional, to populate all three demo agents immediately)* Run the DEMO-ONLY seed script (refuses to run in production):
   ```powershell
   python backend/seed/demo_activity.py
   ```
   To remove seeded demo shifts and pings later:
   ```powershell
   python backend/seed/demo_activity.py --cleanup
   ```
2. **Window 1 — Agent mobile (390px):**
   - Open `http://localhost:5173/login`, resize DevTools to `390px`, and sign in as `agent1`.
   - Confirm **Shift off** shows `"Location is never tracked when your shift is off."`.
   - Tap **Start shift** and allow browser location access. Confirm the persistent line `"Location sharing is ON while your shift is active."` appears.
   - Tap **My progress** in the bottom navigation to inspect `agent1`'s own today/week stats and rank text (`No ranking yet` if idle, or `#N of M` with no other agent's name or amount).
3. **Window 2 — Manager laptop (1280px):**
   - Open `http://localhost:5173/login` in a second/private window and sign in as `l2manager` (or `l1manager` / `exec` to also inspect Team comparison and Portfolio by city).
   - You land on **Overview** (`/overview`): review real KPIs (only `CONFIRMED` payments count), expand **Illustrative assumptions: view formula** under **Cost per recovery**, and check the plain SVG DPD ageing chart + data table fallback, status breakdown, channel split, and masked recent activity feed.
   - Open **Live map** (`/map`): watch `Agent One Demo` appear with a green **Live** marker (and `Agent Three Demo` as **Stale** if `demo_activity.py` ran). Click an agent in the side list to focus the map, toggle **Agents**/**Cases** layers, and open **Agent trail** to view the chronological timeline + map polyline (audited as `LOCATION_VIEWED` without coordinates).
   - Open **Agents** (`/agents`): review the real leaderboard (`"Ranked by confirmed collections. Idle agents show zero."`) and sort by different columns.
4. **Cleanup:** Tap **End shift** in Window 1 to immediately stop location sharing.

---

## Security & Privacy Demo (Module 9A)

1. **Login as `agent1` and reveal a phone number:**
   - Open `http://localhost:5173/login` (mobile `390px` view) and sign in as `agent1`.
   - Open Ramesh Patil (`CASE-0001`). Confirm phone (`98XXXXX210`), email (`r*****@demo.invalid`), area (`Pune, 411030`), and account (`XXXX-0001`) are all masked.
   - Tap **Show phone number**, confirm the notice `"This is logged."`, pick **Call borrower**, and tap **Confirm reveal**.
   - Show the `tel:` link and 30-second auto-hide countdown (DevTools confirms `Cache-Control: no-store` and nothing written to `localStorage`/`sessionStorage`/URL). Wait 30 seconds (or observe it count down) to confirm it hides back to `98XXXXX210`.
2. **Inspect the Audit page and reveal count:**
   - Sign in as `l2manager` (laptop `1280px` view), open **Cases** -> Ramesh (`CASE-0001`), and confirm **Contact reveals** shows `"Contact revealed 1 time"` (never the full phone).
   - Open **Audit** (`/audit`): confirm the read-only note (`"Audit rows are append-only and hash-chained. This screen is read-only."`), filter by `CONTACT_REVEALED`, and show `details` contains `agent_id`, `case_id`, and `reason` only — never the phone number. *(Note: `GET /audit` is scoped to the L2 manager's team; **Verify chain** and **Export CSV** require `l1manager` or `exec` per RBAC.)*
   - Sign in as `l1manager` (or `exec`), open **Audit** (`/audit`), and click **Verify chain** -> green banner with icon + text confirming row count and check time.
3. **Prove the audit trail cannot be edited (tamper demo):**
   - From the project root (non-production only), run:
     ```powershell
     python scripts/tamper_demo.py
     ```
   - Point out that it copies the DB to a temporary directory, modifies row `id=1` in the **copy only**, detects the broken hash chain (`TAMPER DETECTED: hash chain verification failed at row id=1!`), and deletes the temporary copy.
   - Click **Verify chain** in the UI again -> still green (real database untouched).
4. **Borrower opt-out & skipped nudge:**
   - Send a mock nudge to Sneha (`CASE-0002`) from **Allocation** (or `POST /cases/{sneha_id}/nudges` with `at: "2026-12-19T10:00:00+05:30"`).
   - Open the returned `/pay/{token}` link in a browser and click **Stop reminder messages**.
   - Show the confirmation: `"You will not receive more reminder messages. Your loan balance is unchanged and you can still pay with this link."` (and confirm **Pay now** stays active).
   - Send another nudge to Sneha (`POST /cases/{sneha_id}/nudges`) -> confirm response is `SKIPPED` with `DO_NOT_CONTACT`, visible in Sneha's **Contact history** inside the case drawer (with `Opted out (BORROWER_LINK)` and manager set/clear control).

---

## Voice note and sentiment (Module 10)

1. *(Optional, once per demo environment — refuses production)* Seed sample notes across Pune, Nashik, Mumbai, Nagpur, Bengaluru (Karnataka), and Ahmedabad (Gujarat):
   ```powershell
   python backend/seed/demo_notes.py
   ```
   To clean up later:
   ```powershell
   python backend/seed/demo_notes.py --cleanup
   ```
2. **Record a Marathi voice note as `agent1` in Chrome or Edge (390px view):**
   - Open `http://localhost:5173/login`, resize DevTools to `390px`, and sign in as `agent1`.
   - Open **Ramesh Patil** (`CASE-0001`). Scroll to **Borrower note** (defaults to **Marathi (`मराठी`)**).
   - Tap **Voice**, allow the microphone, and say a short Marathi phrase (for example `"पुढच्या शुक्रवारी पैसे नक्की देईन"`). Point out the live listening state, interim transcript, and Stop button — and remind judges that **audio is never recorded or stored** (only the confirmed text is sent).
   - Edit the transcript if needed, pick optional **Reason** (`MEDICAL`) and a **Stated promised date**, then tap **Save note**.
   - Show the rule-based sentiment chip (icon + text), timestamp, `VOICE` badge, and the **Create promise from this note** button (note that no promise is created until the agent saves it in **Promise to pay**).
   - *(Optional)* Show **Brave** or denied mic displays `"Voice input is not available in this browser. Type the note instead."` while typing works normally.
3. **Manager inspects Ramesh's drawer and overrides sentiment if needed:**
   - Sign in as `l2manager` (or `exec`) at `1280px` width in a second window.
   - Open **Cases** -> **Ramesh (`CASE-0001`)**. Scroll to **Borrower notes** to show language, `Voice` icon + text, sentiment chip, timestamp, note text, and matched starter-lexicon words.
   - *(Optional)* Click **Correct label**, choose a corrected label with a reason, and save to show the original rule-based label is preserved and audited (`NOTE_SENTIMENT_OVERRIDDEN`).
4. **Manager Sentiment map (State, City, Case):**
   - Open **Sentiment** (`/sentiment`).
   - Show the disclaimer: `"Rule-based sentiment from agents' notes. Starter lexicon. Groups under the privacy minimum are hidden."`
   - **State** tab: point out bubbles sized by note count with **both shape/symbol AND text** (Maharashtra and Karnataka visible; Gujarat shows **`Not enough notes to show (privacy minimum)`**).
   - **City** tab: Pune, Nashik, and Mumbai visible; Nagpur and Ahmedabad suppressed below the 3-note privacy floor.
   - **Case** tab: masked `CASE-XXXX` and first name only, with zero note text.

---

## Multilingual reminder (Module 10)

1. Trigger a mock nudge to **Sneha Kulkarni** (`CASE-0002`, `preferred_language: mr`) during allowed hours (`at: "2026-12-19T10:00:00+05:30"` via **Allocation** or `POST /cases/{sneha_id}/nudges`).
2. Confirm **Contact history** in the manager case drawer displays **Marathi** on the sent attempt and the Marathi fair-practice message (drafted for demo, includes `STOP` opt-out and payment link).
3. Open the returned `/pay/{token}` link in a browser (390px view):
   - Confirm it defaults to **मराठी** (amount due, pay button, opt-out link, and `"डेमो पेमेंट, खरे पैसे नाहीत"` demo banner).
   - Toggle **हिन्दी** and **English** to show instant switching with zero personal data added.
   - Verify no note text or unmasked PII appears anywhere in `audit_logs` (`NOTE_CAPTURED` stores IDs, language, source, and sentiment label only).

---

## Learning loop and manager override (Module 9B)

1. **Honest empty state first (1280px, `l1manager`):**
   - Open `http://localhost:5173/login` and sign in as `l1manager`.
   - Click **Learning** (`/learning`). Confirm **Pending suggestions** honestly shows **`Not enough data yet`** (for example `0 of 20 decided cases required`) and the banner explains **rule-weight tuning from outcomes** with no ML accuracy claim.
   - *(Optional)* Sign in as `l2manager` to show the read-only banner, lock badges in the sidebar, and disabled governance buttons.
2. **Seed DEMO-ONLY outcomes (refuses production):**
   ```powershell
   python backend/seed/demo_outcomes.py
   ```
   Confirm `26` `DEMO-M9B-*` cases (`24` decided across confirmed payments, promises, no-contact, plus `1` disputed and `1` still-open) are created idempotently.
3. **Recompute, approve, and rescore (`l1manager`):**
   - Refresh `/learning`. **Decided outcomes** updates to `24 / 20`, and all 7 outcome columns populate in **Outcome table (confirmed data only)**.
   - Click **Recompute suggestions** → **Confirm recompute**. Review the `±20%` capped proposals and `n=...` evidence rationales (zero borrower PII).
   - Click **Approve** on **Days past due (DPD)** (`35` → `42`), show that an empty note is blocked inline, enter a review note, and click **Confirm approve**. Point out that `Active model version` bumps from `rules-v1` to **`rules-v2`** and **Decision history** updates without auto-rescoring existing cases.
   - Click **Rescore open cases** → **Confirm rescore**. Show the result summary (rescored open count, skipped paid/closed count, and band changes such as `CASE-0008` `LOW` to `MEDIUM`).
4. **Manager score override on Ramesh (`l1manager`, `/cases`):**
   - Open **Cases** (`/cases`), click **Ramesh Patil** (`CASE-0001`).
   - Show the **Next best actions** list with plain-language reasons and the rule-based hint disclaimer (no raw note text echoed).
   - Under **Score override**, click **Set score override**, pick **Exact score (0 to 100)** = `60` (computed score is `99` under `rules-v2`), test that a `< 10`-character reason is blocked inline, enter a reason (for example `QA review priority adjustment after field escalation`), and click **Save override**.
   - Show the **`Manager override`** chip and active override banner in both the drawer and Cases table (`Computed 99`), and point out Ramesh immediately moved in queue order.
5. **Agent sees override badge & read-only hints (`390px`, `agent1`):**
   - Resize DevTools to `390px`, log out, sign in as `agent1`, and open **Ramesh Patil** (`CASE-0001`).
   - Show the **`Manager override`** chip, amber banner (computed `99` → `60`, manager name, expiry, reason), read-only **Next best actions**, and confirm no override edit/revoke buttons appear.
6. **Cleanup (optional):**
   ```powershell
   python backend/seed/demo_outcomes.py --cleanup
   ```
   Removes only `DEMO-M9B-*` cases and unapproved `PENDING` suggestions (never touches Ramesh, Sneha, or `DEMO-M10-*`).

---

## Switch language live (Module 12)

> **Note:** Hindi (`हिन्दी`) and Marathi (`मराठी`) UI strings are **AI-drafted for demo** and pending native-speaker review.

1. Open `http://localhost:5173/login` in **English** (default if browser language is English).
2. Use the top-right language switcher to switch to **हिन्दी** — headings, labels, helper text, and buttons update immediately without reloading (`<html lang="hi">`).
3. Sign in as `agent1` (at `390px` width): open the **Agent worklist** (`/agent`) and tap **Ramesh Patil** (`CASE-0001`). Confirm UI chrome is in Hindi while `CASE-0001`, masked values (`98XXXXX210`, `XXXX-1234`), and rupee amounts (`₹48,000`) remain unchanged.
4. Switch the language dropdown to **मराठी** (`<html lang="mr">`). Check the case detail sections, bottom nav, and **Profile** (`/agent/profile`) switcher stay in sync.
5. Sign in as `l1manager` (or `l2manager`) at `1280px` width in a second window: open **Cases** (`/cases`) and **Audit** (`/audit`) in Marathi, then toggle back to Hindi and English to show instant switching with zero reload.

---

## Generate 50-case demo CSV

Use the deterministic generator to produce `backend/seed/demo_cases_50.csv` without touching the live database:

```powershell
python backend/seed/generate_demo_csv.py --count 50 --seed 42 --out backend/seed/demo_cases_50.csv
```

- Pass `--force` to overwrite an existing output file (refused by default).
- Pass `--with-errors 3` to append deliberately invalid rows (bad 5-digit pin code, negative overdue amount, missing phone) for demonstrating the skipped-rows report and formula-safe CSV export.
- Contains **50 fictional accounts** matching `backend/seed/sample_cases.csv` columns: anchor cases **Ramesh Patil** (`DEMO-ACC-0001`, Pune `411030`, Rs 48,000, DPD 92) and **Sneha Kulkarni** (`DEMO-ACC-0002`, Nashik `422001`, Rs 6,500, DPD 12), plus 48 generated cases across **5 states** (`Maharashtra`, `Karnataka`, `Gujarat`, `Delhi`, `Madhya Pradesh`), **11 cities**, illustrative pin codes from `backend/seed/pincode_coords.csv`, DPD buckets `1-30` (18), `31-60` (12), `61-90` (10), `90+` (10), sequential test phones (`9000000001+`), `@demo.invalid` emails, and languages `en` (20), `hi` (15), `mr` (15).
- Upload it through **Intake** (`/intake`) when you are ready to seed a demo database.
