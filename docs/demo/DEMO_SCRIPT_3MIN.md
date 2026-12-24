# RecoverIQ — 3-Minute Demo Script

> **Honesty reminder:** Say clearly that **payment gateway, SMS, WhatsApp, and email are MOCK services**, all borrower records are **fictional/illustrative**, and Hindi/Marathi text is **AI-drafted pending native-speaker review**.

## Setup Before Starting (Run Earlier)
- Build a clean throwaway demo DB (never touches `backend/recoveriq.db`):
  ```powershell
  python scripts/demo_reset.py --target demo\stage_demo.db
  ```
- Point the backend at `demo\stage_demo.db` (`DATABASE_URL=sqlite:///demo/stage_demo.db` in your shell env, `ENVIRONMENT=development`), start backend (`:8000`) and frontend (`:5173`).
- Keep **two browser windows** open side by side:
  - **Window A (Phone / `390px` DevTools):** `http://localhost:5173/login` — ready for `agent1` (and a third clean tab for `/pay/{token}`).
  - **Window B (Laptop / `1280px`):** `http://localhost:5173/login` — signed in as `l2manager` (or `l1manager` if you want to show Audit **Verify chain** without switching).
- Keep a **terminal** open at the project root with the two checkpoint commands ready to copy-paste.

---

## Minute-by-Minute Plan

### 0:00 – 0:25 | Opening & Manager Queue (Window B, `1280px`, `l2manager`)
- **Click:** Open **Cases** (`/cases`), point at the top row **Ramesh Patil** (`CASE-0001`, Pune `411030`, `₹48,000`, score `92`, `FIELD`, `agent1`).
- **Click:** Type `Sneha` in search -> click **Sneha Kulkarni** (`CASE-0002`, Nashik `422001`, `₹6,500`, score `21`, `DIGITAL`, unassigned).
- **Say (bullet cues):**
  - One account = one case (duplicates blocked at CSV intake).
  - Every case gets a 0–100 rule-based score with readable reasons — no black box.
  - High score goes to a field agent; low score goes to digital nudges.
  - Notice masked phone (`98XXXXX210`), masked email, and masked account (`XXXX-0001`).

### 0:25 – 1:15 | Field Agent Flow: Ramesh + Suggested Route (Window A, `390px`, `agent1`)
- **Click:** Sign in as `agent1` -> tap **Today's route** (`/agent/route`) *(~20s)* -> show numbered stops, straight-line distance comparison (**Current order** vs **Suggested order**), and say explicitly: **"Suggestion only, straight-line pin-code distance — not road routing or traffic aware."**
- **Click:** Go back -> tap **Ramesh Patil** (`CASE-0001`).
- **Click:** Tap **Check in at location** -> pick **Promise discussed** -> **Save check-in** (GPS + UTC timestamp).
- **Click:** Scroll to **Borrower note** (defaults to Marathi) -> tap **Voice** -> say `"पुढच्या शुक्रवारी पैसे नक्की देईन"` -> **Save note** (fallback: type it if mic unavailable).
- **Click:** Scroll to **Promise to pay** -> keep `48000`, pick date within 14 days -> **Record promise**.
- **Say (bullet cues):**
  - Agent sees only own assigned cases; PII stays masked until audited 30-second reveal.
  - Audio is never recorded or stored — only confirmed transcript text, encrypted at rest.
  - Recording a promise sets **Promise made**, never **Paid**.

### 1:15 – 1:50 | Promise Breaks & Escalates (Terminal + Window B, `l2manager`)
- **Fast shortcut (terminal):**
  ```powershell
  python scripts/demo_step_ramesh_break_promise.py --target demo\stage_demo.db
  ```
  *(If you just created the promise in the UI, it finds that open promise and advances the demo clock past the 24-hour grace period.)*
- **Click (Window B):** Open **Escalations** (`/escalations`) -> show Ramesh escalated with score rising `92 -> 99`, broken promises `1 -> 2`, status **NOT** `Paid`/`Closed`.
- **Click:** **Acknowledge** -> choose `RE-VISIT` -> type short note -> **Confirm acknowledgement**.
- **Say (bullet cues):**
  - Background worker (or manual check) evaluates promises idempotently.
  - Broken promise escalates to the L2 manager and appends a new score row — history is never overwritten.

### 1:50 – 2:35 | Digital Nudge, Quiet Hours & Payment: Sneha (Terminal + Tab C `390px`)
- **Run in terminal:**
  ```powershell
  python scripts/demo_step_sneha_nudge.py --target demo\stage_demo.db
  ```
  - Point at terminal line 1: 9 PM IST -> `BLOCKED_QUIET_HOURS` (`20:00–08:00 Asia/Kolkata`).
  - Point at terminal line 2: 10 AM IST -> `SENT` via `WHATSAPP` (`lang=mr`, `mock=True`), copy printed `/pay/...` URL.
- **Click (Tab C, no login, `390px`):** Open `/pay/{token}` -> show Marathi default, switch briefly to English, point at **Demo payment, no real money**.
- **Click:** **Pay now (demo gateway)** -> show **Waiting for confirmation** -> click **Confirm (MOCK)** -> show **MOCK RECEIPT** (`XXXX-0002`, `₹6,500`).
- **Say (bullet cues):**
  - Quiet hours (8 PM–8 AM IST) and weekly cap (3/week) block contact before sending.
  - Borrower has no login — one-time link shows first name and amount due only.
  - Marked `PAID` only after HMAC-SHA256 webhook confirmation with idempotency keys.

### 2:35 – 3:00 | Live Visibility & Audit Trail (Window B, `1280px`)
- **Click:** **Overview** (`/overview`) -> KPIs count **confirmed payments only**; mention illustrative cost-per-recovery formula.
- **Click:** **Audit** (`/audit`) -> show `PAYMENT_CONFIRMED`, `PROMISE_BROKEN`, `NUDGE_BLOCKED` with zero borrower PII and no edit/delete buttons.
- **Say (closing cue):**
  - One case. One trail. Full visibility — from CSV intake to gateway-confirmed receipt.
  - Payments and messages are mocked today; the architecture is PostgreSQL, Redis, Docker, and real webhook/provider interfaces ready for bank pilot integration.

---

## Failure Recovery (Fastest Fixes)

| What breaks | Fastest recovery |
| --- | --- |
| Backend not reachable / 500 | Check terminal running `uvicorn`; verify `DATABASE_URL` points to `demo\stage_demo.db`; restart `uvicorn`. Fallback: show pre-recorded backup video or `docs/qa-screenshots/final-*.png`. |
| Location blocked in browser | Allow location permission in address bar lock icon; if still blocked (non-HTTPS Wi-Fi), switch to `localhost:5173` or skip GPS check-in and say "browsers require HTTPS/localhost for GPS; showing `demo_activity.py` pings on Live Map instead." |
| Voice unsupported (Brave/Firefox/offline) | Type the Marathi sentence directly in the textarea (`"पुढच्या शुक्रवारी पैसे नक्की देईन"`) and note honestly: "Web Speech API works in Chrome/Edge online; typing fallback works in every browser." |
| Map tiles blank / venue Wi-Fi offline | Keep **Overview** (`/overview`), **Cases** (`/cases`), and **Audit** (`/audit`) as primary views; on `/map` and `/sentiment`, point to the tabular lists/cards beside the map (zero dependency on tile downloads). |
| Wrong DB state (Ramesh already broken / Sneha already paid) | Stop talking about live click recovery — immediately run `python scripts/demo_reset.py --target demo\stage_demo.db --force` (backs up old file, rebuilds clean DB in ~5 seconds), then refresh both browser windows. |
| 401 on demo-login buttons | Type username (`agent1` / `l2manager`) and password from `DEMO_SEED_PASSWORD` directly instead of debugging `.env` on stage. |
