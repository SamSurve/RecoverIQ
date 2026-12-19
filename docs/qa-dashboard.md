# Manual QA Checklist — Module 8B Dashboards, Live Map & Agent Progress

Run backend (`uvicorn app.main:app --app-dir backend --reload`) and frontend (`cd frontend; npm run dev`) with `ENVIRONMENT=development`. Check manager pages at **1280px** and **1024px**, and agent screens at **390px**.

## 1. Two-window live shift & map test
- [ ] **Window A (390px mobile viewport):** Sign in as `agent1` -> confirm **Shift off** and `"Location is never tracked when your shift is off."`.
- [ ] Confirm no `/agent/location` requests appear in DevTools Network while shift is off.
- [ ] Tap **Start shift** -> allow browser location permission -> confirm persistent notice `"Location sharing is ON while your shift is active."` and first `POST /agent/location` returns `stored: true`.
- [ ] **Window B (1280px laptop viewport):** Sign in as `l2manager` -> lands on **Overview** (`/overview`).
- [ ] Open **Live map** (`/map`) -> confirm `Agent One Demo` appears in **Agents on shift** with a green **Live** badge (icon + text) and marker on the Leaflet map with visible **OpenStreetMap** attribution.
- [ ] Click `Agent One Demo` in the side list -> map pans/zooms to their pin.
- [ ] Toggle **Agents** and **Cases** layers off and back on -> markers toggle properly. Confirm risk-band legend uses shape/letter + text (`H`, `M`, `L`), not color alone.
- [ ] Wait 15s -> confirm `"Updated N seconds ago"` refreshes; click **Pause auto-refresh** -> polling pauses.
- [ ] **Window A:** Hide/minimize tab or switch away -> confirm location pings pause while hidden. Tap **End shift** -> confirm banner clears and pings stop completely.
- [ ] Try simulating GPS permission denied in Window A during an active shift -> clear message and **Retry** button appear.

## 2. Demo activity seed & STALE state
- [ ] Run `python backend/seed/demo_activity.py` from project root.
- [ ] Reload **Live map** -> confirm `agent1` and `agent2` display **Live**, and `agent3` displays **Stale (14 min)** (icon + text).
- [ ] Confirm `demo_activity.py` refuses to run if `ENVIRONMENT=production`.
- [ ] Run `python backend/seed/demo_activity.py --cleanup` afterward to verify clean removal.

## 3. Agent trail & privacy audit
- [ ] Click **Agent trail** (`/map/trail`), choose `agent1` and today's date -> visits and shift pings render as a timeline and map pins/polyline.
- [ ] Confirm note states only agents in the manager's visible team appear.
- [ ] Verify `audit_logs` contains `SHIFT_STARTED`, `SHIFT_ENDED`, and `LOCATION_VIEWED` with **no** `latitude`/`longitude` values, and `verify_audit_chain` returns `(True, None)`.

## 4. Overview dashboard, ageing, cost formula & portfolio
- [ ] On **Overview** (`/overview`), verify KPI tiles show real numbers from DB (only `CONFIRMED` payments count as collected).
- [ ] Click **Illustrative assumptions: view formula** -> verify visits, nudges sent, calls, unit costs, total cost, confirmed collected, and formula display transparently (or `No data` + reason when nothing is collected).
- [ ] Confirm **DPD ageing breakdown** renders the plain SVG bar chart with labelled axes and matching data table fallback below it.
- [ ] Confirm **Cases by status**, **Channel split**, and **Recent activity** show masked refs (`CASE-xxxx`) and borrower first names only (no phone, email, address, or account number).
- [ ] Test **Intake date from / to** filter and **Clear**.
- [ ] Sign in as `l1manager` -> **Team comparison** appears. Sign in as `exec` -> both **Team comparison** and **Portfolio by city** appear.

## 5. Real leaderboard & agent progress
- [ ] Open **Agents** (`/agents`) -> confirm note `"Ranked by confirmed collections. Idle agents show zero."`, idle agents show zeros (no fabricated rows), and sortable headers update `aria-sort`.
- [ ] As `agent1` at 390px, tap **My progress** in bottom navigation -> shows today & this week visits/calls, confirmed collected, promises kept/broken, and rank text (`#1 of 3` or `No ranking yet` for an idle agent). Confirm no other agent's name or amount is shown.

## 6. Role guards & masking
- [ ] As `agent1`, try opening `/overview`, `/map`, `/map/trail`, and `/agents` -> redirected to `/agent` every time.
- [ ] As `l2manager`, try opening `/agent/progress` -> redirected to `/overview`.
- [ ] Inspect network responses and UI text across Overview, Live map, Trail, and Agents -> zero phones, emails, street addresses, or full account numbers displayed.
