# RecoverIQ — 7-Minute Demo Script

> **Honesty reminder:** Clearly state that **payment gateway, SMS, WhatsApp, and email are MOCK**, all borrower data is **fictional/illustrative**, and Hindi/Marathi UI strings and the starter sentiment lexicon are **AI-drafted pending native-speaker review**.

## Setup Before Starting
1. Build a fresh throwaway demo DB (never touches `backend/recoveriq.db`):
   ```powershell
   python scripts/demo_reset.py --target demo\stage_demo.db
   ```
   Verified starting counts from `demo_reset.py`:
   - `6` demo users (`exec`, `l1manager`, `l2manager`, `agent1`, `agent2`, `agent3`)
   - `50` cases from `demo_cases_50.csv` (`0` skipped, `28` field, `22` digital, `13` allocated, `15` unassigned)
   - `81` total cases (includes `5` `DEMO-M10-*` multi-state note cases + `26` `DEMO-M9B-*` learning outcome cases)
   - `3` active shifts, `7` pings, `18` notes (`en`: 9, `hi`: 4, `mr`: 5), `learning_decided=24/20`
   - Ramesh (`CASE-0001`): `FIELD`, `ASSIGNED` to `agent1`, score `92`, open promises `0`
   - Sneha (`CASE-0002`): `DIGITAL`, `NEW`, unassigned, score `21`, payments `0`, preferred language `mr`
2. Start backend (`:8000`) pointed at `demo\stage_demo.db` (`ENVIRONMENT=development`) and frontend **production build preview** (`npm --prefix frontend run build` then `npx --prefix frontend vite preview --host localhost --port 5173`) if demonstrating **offline mode** (the service worker only registers on production builds, not `npm run dev`).
3. Keep open:
   - **Window A (`390px`):** Agent phone view (`/login`).
   - **Window B (`1280px`):** Manager laptop view (`/login`, start as `l1manager` so Audit Verify and Learning are unlocked; switch to `l2manager` only if demonstrating read-only locks).
   - **Tab C (`390px`, private/incognito):** Ready for Sneha's no-login `/pay/{token}` link.
   - **Terminal:** Project root for checkpoint scripts and `tamper_demo.py`.

---

## Segment-by-Segment Plan (7 Minutes)

### 0:00 – 0:45 | Problem, Intake, Scoring & Routing (Window B, `1280px`, `l1manager`)
- **Click:** **Overview** (`/overview`) -> KPIs (confirmed payments only), DPD ageing SVG chart + table fallback, illustrative cost-per-recovery formula disclosure.
- **Click:** **Intake** (`/intake`) -> point at **Download sample CSV** link and mention duplicate blocking + skipped-row CSV formula neutralization.
- **Click:** **Allocation** (`/allocation`) -> show workload bars against capacity (`25`) and unassigned cases with live reason (`NO_AGENT_FOR_PIN` for non-demo cities).
- **Cue:** "One account, one case. High risk (`>= 50`) goes to field; low risk goes to digital."

### 0:45 – 1:45 | Field Agent Workflow + Marathi Voice Note (Window A, `390px`, `agent1`)
- **Click:** Log in as `agent1` -> open **Ramesh Patil** (`CASE-0001`).
- **Click:** Tap **Show phone number** -> pick **Call borrower** -> **Confirm reveal** -> point out 30-second countdown, memory-only `tel:` link, and `"This is logged."`
- **Click:** Tap **Check in at location** -> **Promise discussed** -> **Save check-in**.
- **Click:** **Borrower note** -> Marathi (`मराठी`) -> tap **Voice** -> speak `"पुढच्या शुक्रवारी पैसे नक्की देईन"` (or type if offline/unsupported) -> pick reason `MEDICAL` -> **Save note**. Show rule-based sentiment chip (`starter lexicon`).
- **Click:** **Promise to pay** -> `48000` -> date within 14 days -> **Record promise**.
- **Cue:** "Audio is never stored. Promise recorded sets `PROMISE_MADE`, never `PAID`."

### 1:45 – 2:30 | Offline Mode & Safe Sync (Window A, `390px`, `agent1`)
- **Click:** Open DevTools -> **Network** -> **Offline**. Show amber **Offline** banner and **Sync status** chip.
- **Click:** Log a **Call** (outcome: `No answer`) -> show immediate **Waiting to sync** status. Point out **Collect payment**, **Show phone number**, **Dispute**, **Start shift**, and **Voice** are disabled (`Needs a connection`).
- **Click:** Restore Network -> **Online** -> open **Sync** (`/agent/sync`) -> tap **Sync now** (or let auto-backoff run) -> show `APPLIED` (`recorded_offline: true`).
- **Cue:** "Only visits, calls, typed notes, and promises sync offline with UUID idempotency keys. Cache stores masked data only and wipes on logout or 15-min idle."

### 2:30 – 3:15 | Promise Breaks & Escalation (Terminal + Window B, `l1manager`)
- **Run in terminal:**
  ```powershell
  python scripts/demo_step_ramesh_break_promise.py --target demo\stage_demo.db
  ```
- **Click (Window B):** **Escalations** (`/escalations`) -> show Ramesh escalated (`92 -> 99`, broken promises `2`, `ASSIGNED`/`IN_PROGRESS`, **NOT** `PAID`).
- **Click:** **Acknowledge** -> `RE-VISIT` -> note -> **Confirm acknowledgement**.
- **Cue:** "Atomic conditional update prevents double escalation. Score history is append-only."

### 3:15 – 4:15 | Digital Nudge, Quiet Hours, Opt-Out & Mock Payment: Sneha (Terminal + Tab C, `390px`)
- **Run in terminal:**
  ```powershell
  python scripts/demo_step_sneha_nudge.py --target demo\stage_demo.db
  ```
  Show 9 PM IST `BLOCKED_QUIET_HOURS` and 10 AM IST `SENT` (`WHATSAPP`, `mr`, `mock=True`).
- **Click (Tab C, no login):** Open printed `/pay/{token}` link -> default **मराठी** -> toggle **हिन्दी** -> **English**.
- **Optional (10 sec):** Explain **Stop reminder messages** (sets `do_not_contact=true` without cancelling debt or blocking payment — skip clicking if you want to show follow-up reminders, or click it to prove future nudges return `SKIPPED / DO_NOT_CONTACT`).
- **Click:** **Pay now (demo gateway)** -> show **Waiting for confirmation** -> **Confirm (MOCK)** -> **MOCK RECEIPT** (`XXXX-0002`, `₹6,500`).
- **Cue:** "Marked `PAID` only after HMAC-SHA256 webhook confirmation inside one DB transaction."

### 4:15 – 5:00 | Live Map, Suggested Route, Sentiment Map & Leaderboard (Window B, `1280px`)
- **Click:** **Live map** (`/map`) -> show `LIVE` (`agent1`, `agent2`) vs `STALE` (`agent3`, >10 min). Emphasize shift-only consent (no pings off-shift, never stored in audit logs).
- **Click:** **Trail** -> **Route** tab (`/map/trail?tab=route`) *(~20s)* -> pick `agent1`, show numbered pin-code stops, dashed line, and straight-line distance comparison (**Current order** vs **Suggested order**). Say honestly: **"Suggestion only — straight-line haversine between pin-code centres, not road routing or traffic aware, with no fuel/time/cost savings claim."**
- **Click:** **Sentiment** (`/sentiment`) -> toggle **State** / **City** / **Case**. Point out the privacy floor (`< 3` notes suppressed: `"Not enough notes to show (privacy minimum)"`), shape+text bubbles, and starter-lexicon disclaimer.
- **Click:** **Agents** (`/agents`) -> real leaderboard from confirmed collections only (no fabricated rankings).

### 5:00 – 5:50 | Learning Loop & Manager Score Override (Window B, `1280px`, `l1manager`)
- **Click:** **Learning** (`/learning`) -> show `24 / 20` decided outcomes across 7 buckets. Click **Recompute suggestions** -> show `±20%` capped proposals (`rules-v1`). Mention **no auto-rescore** and **no ML accuracy claims**.
- **Click:** Open **Cases** (`/cases`) -> **Ramesh** drawer -> show **Next best actions** (read-only) and **Score override** -> set exact score `60` with `>= 10`-char reason -> **Save override** (`Manager override` chip, `Computed 99` preserved).
- **Cue:** "Protected attributes (`language`, `state`, `city`, `pin_code`, gender, caste, religion) are blocked in code by `FORBIDDEN_SCORING_INPUTS`."

### 5:50 – 6:30 | Audit Trail & Tamper-Detection Demo (Window B + Terminal)
- **Click (Window B):** **Audit** (`/audit`) -> filter `CONTACT_REVEALED` (no phone number), show read-only notice -> click **Verify chain** (green banner).
- **Run in terminal:**
  ```powershell
  python scripts/tamper_demo.py
  ```
  Wait — verify `tamper_demo.py` defaults to `backend/recoveriq.db` (read-only copy!). If you want it to copy your stage DB without reading the default DB, note honestly that `tamper_demo.py` copies the source DB into a temp directory, modifies row `id=1` in the copy only, prints `TAMPER DETECTED: hash chain verification failed at row id=1!`, and deletes the temp copy. Confirm **Verify chain** in Window B is still green!

### 6:30 – 7:00 | Live Language Switch & Close (Window A or B)
- **Click:** Top-right language switcher -> switch **English** -> **हिन्दी** -> **मराठी** -> **English** (instant, no reload; `₹48,000`, `CASE-0001`, and `98XXXXX210` stay unchanged).
- **Close (honest cue):** Summarize what is real (PostgreSQL, Redis, Docker, Alembic, Fernet encryption, hash-chained audit, signed webhook handler, offline sync, i18n, basic straight-line route suggestion) vs mock (gateway, SMS, WhatsApp, email) vs draft (Hindi/Marathi & lexicon) vs roadmap (SSO, real gateway, road-network routing/OSRM, ML model, native app).

---

## Failure Recovery Cheat Sheet

| Failure | Fastest Recovery |
| --- | --- |
| Backend unreachable | Check `uvicorn` window; confirm `DATABASE_URL` and `ENVIRONMENT=development`. Fallback: backup video or `docs/qa-screenshots/final-*.png`. |
| Offline SW not active | `sw.js` registers only on production build (`vite preview`), not `npm run dev`. Skip offline click demo and show `docs/qa-screenshots/07b-agent-offline-worklist-390.png`..`07f-agent-sync-complete-390.png`. |
| Location blocked | Enable location for `localhost:5173`; otherwise skip live GPS and show `agent1/2/3` seeded shifts on **Live map**. |
| Voice API unsupported | Type the Marathi text directly; note Web Speech API needs Chrome/Edge + internet. |
| Map tiles offline | Read the side tables on `/map` and `/sentiment` (counts, states, and moods render without OSM tiles). |
| Wrong DB state | Run `python scripts/demo_reset.py --target demo\stage_demo.db --force` (~5 sec, backs up old file first). |
| `tamper_demo.py` missing source DB | If `backend/recoveriq.db` doesn't exist on the demo laptop, run `python -c "from pathlib import Path; import sys; sys.path.insert(0,'scripts'); from tamper_demo import run_tamper_demo; raise SystemExit(run_tamper_demo(Path('demo/stage_demo.db')))"`. |
