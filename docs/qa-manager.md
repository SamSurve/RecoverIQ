# Manual QA Checklist — Module 8A Manager App

Run both backend (`uvicorn app.main:app --app-dir backend --reload`) and frontend (`cd frontend; npm run dev`) with `ENVIRONMENT=development`. Check at **1280px** and **1024px** widths.

## 1. Role guard, shell, and idle warning
- [ ] Sign in as `agent1` and attempt to open `/cases`, `/intake`, `/allocation`, `/escalations`, `/disputes`, and `/settings` directly in the URL bar -> redirected to `/agent` every time.
- [ ] Sign in as `l2manager` -> lands on `/cases` (not a placeholder). Top bar shows `L2 Manager Demo`, `L2 manager`, and `Log out`.
- [ ] Confirm sidebar shows `Cases`, `Intake`, `Allocation`, `Escalations`, `Disputes`, and `Settings (Read only)`.
- [ ] Resize viewport to `1024px` -> sidebar compacts cleanly, no horizontal page overflow, tables scroll inside `.table-scroll`.
- [ ] Stop the backend briefly and click **Refresh** on Cases -> friendly error state with a **Retry** button appears. Restart backend and click **Retry** -> table recovers cleanly.

## 2. Intake (CSV upload from UI)
- [ ] Open **Intake** -> try uploading a `.txt` file -> client-side validation blocks it with a clear message.
- [ ] Upload `backend/seed/sample_cases.csv` with **Allocate automatically after upload** toggled **OFF** first -> summary shows `12` created, `0` updated, `0` duplicates blocked (first run), and `2` skipped rows.
- [ ] Confirm the skipped-rows table masks account numbers (`XXXX-0001`, `XXXX-0002`) and **Download skipped CSV** downloads a valid CSV file.
- [ ] Click **Sample CSV** and confirm the template header matches the 16 documented columns.

## 3. Allocation, workload, reassign, and nudges
- [ ] Open **Allocation** -> click **Run allocation** -> confirmation dialog appears before any API call is sent.
- [ ] Confirm -> button disables while running (cannot double submit), summary displays `routed_field`, `routed_digital`, `allocated`, and `unassigned`.
- [ ] Confirm **Agent workload** displays open cases against capacity (e.g., `2 / 25`) with a bar indicator, pin codes, and DPD bucket counts.
- [ ] For an unassigned case (or after lowering capacity / adding a new pin), click **Reassign**:
  - [ ] Submit empty form -> inline validation errors require both agent and reason.
  - [ ] Choose an active agent from `GET /agents` dropdown (no phone/email shown), enter a reason, review confirmation, and confirm -> workload and queue refresh.
  - [ ] Click **History** on the case -> shows immutable append-only allocation entries.
- [ ] Click **Send nudges now** (with dev-only **Demo time override** set to `2026-12-19T21:00:00+05:30`) -> confirmation dialog -> summary counts `blocked_quiet_hours`.
- [ ] Run `npm run build` and confirm the demo time override control is absent from the production bundle.

## 4. Cases queue and masked drawer
- [ ] Open **Cases** -> default order is `risk_score DESC, dpd DESC, overdue_amount DESC`.
- [ ] Click **DPD** and **Overdue** headers -> `aria-sort` updates (`descending` / `ascending`) and rows re-order.
- [ ] Search `Ramesh` and `CASE-0001` -> returns Ramesh's row; test Status, Channel, Risk band, Pin code, and Default flag filters + Clear.
- [ ] Click Ramesh's row (and test Tab + Enter keyboard access) -> side drawer opens showing:
  - [ ] `CASE-xxxx` reference and `XXXX-0001` masked account.
  - [ ] First name only, masked phone (`98XXXXX210`), masked email (`r*****@demo.invalid`), city/state/pin only (NO street address, NO full phone/email/account number).
  - [ ] Risk reasons, append-only score history, merged timeline, contact history, and promises.
- [ ] Confirm no button anywhere in the UI marks a case `PAID` or `CLOSED`.

## 5. Escalations and Disputes
- [ ] Trigger a broken promise for Ramesh (see `docs/demo-script.md`), then open **Escalations**.
- [ ] Confirm row displays case reference, first name, reason, broken promise date, score before/after (e.g., `92 to 99`), escalated owner, and age.
- [ ] Click **Acknowledge** -> blank note is rejected -> pick `RE-VISIT`, enter a note, confirm -> row updates immediately showing who acknowledged and when, and persists on refresh.
- [ ] Open **Disputes** -> confirm the visible reminder banner states resolving a dispute never closes or pays a case.
- [ ] Click **Resolve** -> pick `ADJUSTMENT_REQUIRED` with blank note -> validation requires a bank note.

## 6. Settings (validation, routing impact, and L2 read-only)
- [ ] As `l2manager`, open **Settings** -> warning banner states read-only view; all inputs, Save buttons, and **Reclassify defaults** are disabled.
- [ ] Log out and sign in as `l1manager` -> open **Settings**.
- [ ] Enter bad values: `field_score_threshold = 150`, `max_cases_per_agent = 250`, `quiet_hours_start = 25:00` -> inline errors block save and no API mutation occurs.
- [ ] Set `field_score_threshold` to `70`, save **Routing**, confirm success notice and audit log row `CONFIG_CHANGED`. Upload a new case scored `60` on **Intake** with auto-route ON -> confirm it routes to `DIGITAL` instead of `FIELD`.
- [ ] Reset `field_score_threshold` back to `50`.
- [ ] Change `default_missed_emis` from `3` to `2`, save **Default classification**, click **Reclassify defaults**, confirm dialog -> displays count of cases changed; re-running reports `0` changed. Reset back to `3` and reclassify.

## 7. Hash-chained audit verification
- [ ] Verify audit integrity from project root:
  ```powershell
  python -c "import sys; sys.path.insert(0, 'backend'); from app.core.database import SessionLocal; from app.services.audit import verify_audit_chain; db = SessionLocal(); print(verify_audit_chain(db))"
  ```
  Expect `(True, None)` with no personal data inside `CONFIG_CHANGED` or `DEFAULTS_RECLASSIFIED` rows.
