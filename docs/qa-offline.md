# Module 5B Manual QA Checklist — Offline Capability & Safe Sync

Test offline mode against the **production preview build** (the service worker registers only in production builds so Vite dev HMR is unaffected):

```powershell
# Terminal 1 (backend)
uvicorn app.main:app --app-dir backend --reload

# Terminal 2 (production frontend build + preview on port 5173)
cd frontend
npm run build
npx vite preview --host localhost --port 5173 --strictPort
```

## 1. Initial Online Cache & Service Worker Check
- [ ] Open Chrome at `http://localhost:5173/login`, open DevTools (`F12`), and set viewport to **390px** mobile width.
- [ ] Sign in as `agent1`.
- [ ] In DevTools -> **Application** -> **Service Workers**: confirm `sw.js` is **activated and running** with scope `http://localhost:5173/`.
- [ ] In DevTools -> **Application** -> **Cache Storage**: open `recoveriq-shell-*`. Confirm **only static app-shell assets** (`/`, `/index.html`, `/assets/*`, `/icons/*`, `/manifest.webmanifest`) are cached — **zero API URLs** (`/cases`, `/auth`, `/sync`, etc.).
- [ ] Open **Ramesh Patil** (`CASE-0001`) while online so the case detail bundle is saved in IndexedDB.
- [ ] In DevTools -> **Application** -> **IndexedDB** -> `recoveriq-offline-v1`:
  - [ ] Confirm `worklist` and `cases` contain masked data only (no full phone, no email unmasked, no raw `account_number`, no JWT token or password).
  - [ ] Confirm `cases` -> `notes` contains only notes authored by `agent1` (no other agent's notes).

## 2. Offline Mode & Recording Actions
- [ ] In DevTools -> **Network**, change throttling from `No throttling` to **Offline**.
- [ ] Confirm the header chip changes to **Offline** (icon + text, amber outline).
- [ ] **Reload the page (`Ctrl+R`) while Offline** on `/agent`.
  - [ ] Confirm the app shell opens cleanly (no browser dinosaur page, no redirect to `/login`).
  - [ ] Confirm cached worklist cards appear with banner: **`You are offline. Showing saved data from [date/time].`**
  - [ ] Confirm **Start shift** is disabled with message `"Needs a connection to start live location sharing."`
- [ ] Tap **Ramesh Patil** (`CASE-0001`) while Offline.
  - [ ] Confirm the offline banner shows the saved timestamp.
  - [ ] Confirm **Show phone number**, **Raise a dispute**, **Collect payment**, and **Voice** are all disabled with clear **`Needs a connection`** messaging.
- [ ] Record a **GPS check-in**, **Log a call**, and **Borrower note** (typed) while Offline.
  - [ ] Confirm each action immediately displays **Waiting to sync** (single notice per section, no duplicate banners).
  - [ ] Confirm the header chip updates to **Offline · 3** and the bottom nav shows **Sync (3)**.
  - [ ] Confirm case status never changes to `PAID` or `CLOSED`.

## 3. Sync Screen & Logout Warning
- [ ] Tap the header **Offline · 3** chip or **Sync (3)** bottom nav tab (`/agent/sync`).
  - [ ] Confirm page scrolls to the top cleanly.
  - [ ] Confirm **Sync now** is disabled with `"Needs a connection to sync..."`.
  - [ ] Confirm all 3 actions appear under **Pending (3)** with captured timestamps.
- [ ] Tap **Log out** while offline with unsynced items.
  - [ ] Confirm the **Unsynced offline actions** modal warns `"You have 3 actions waiting to sync."`
  - [ ] Tap **Cancel** -> confirm you remain signed in and all 3 pending items remain intact.

## 4. Reconnect, Verify Sync & No Duplicates
- [ ] In DevTools -> **Network**, switch throttling back to **No throttling**.
- [ ] Confirm the app syncs automatically (or tap **Sync now**).
- [ ] Confirm `/agent/sync` moves all 3 items to **Synced (3)** and sets **Pending (0)**.
- [ ] Open **Ramesh Patil** (`CASE-0001`) and check **Case timeline** and **Borrower notes**.
  - [ ] Confirm **exactly one** visit, **one** call, and **one** note were added (no duplicates).
  - [ ] Confirm records captured more than 2 minutes before server receipt show the **Recorded offline** badge (icon + text).
- [ ] Sign in as `l2manager` at **1280px** width and open **Audit** (`/audit`).
  - [ ] Confirm `SYNC_BATCH_APPLIED` shows counts only (`total`, `applied`, `duplicate_ignored`, `rejected`, `applied_by_type`) with **no PII, GPS coordinates, or note text**.

## 5. Rejected Item & Logout Cleanup
- [ ] Test a rejected item (e.g., an offline promise whose date is in the past or conflicts with an existing `OPEN` promise).
  - [ ] Confirm the item stays visible under **Rejected** with the exact server reason and **1 rejected** chip in the header.
  - [ ] Confirm clicking **Sync now** keeps the warning `"Nothing pending to sync. Review rejected actions below."` until dismissed.
  - [ ] Click **Dismiss** -> confirm it clears cleanly.
- [ ] Click **Log out** (confirm if prompted) and inspect DevTools -> **Application** -> **IndexedDB** -> `recoveriq-offline-v1`.
  - [ ] Confirm **all 4 stores** (`worklist`, `cases`, `outbox`, `sync_log`) contain **0 entries**.
