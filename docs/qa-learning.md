# Module 9B Manual QA Checklist — Learning Loop, Override, Sync Token & Hardening

Use this checklist when reviewing Module 9B against `http://localhost:5173` and `http://127.0.0.1:8000`.

## Preconditions
- [ ] `ENVIRONMENT=development` (not `production`).
- [ ] `backend/init_db.py` / server startup ran cleanly (`scoring_suggestions` and `case_score_overrides` tables created).
- [ ] `backend/seed/seed_users.py` seeded `exec`, `l1manager`, `l2manager`, `agent1`–`agent3`.
- [ ] `sample_cases.csv` uploaded and routed so Ramesh Patil (`CASE-0001`) exists.

## 1. Honest Empty State & L2 Read-Only View (`1280px`)
- [ ] Sign in as `l1manager`, open **Learning** (`/learning`).
- [ ] Sidebar shows all 12 items (including `Learning`) with no clipping or overflow.
- [ ] Explanation states rule-weight tuning from outcomes; no black-box model or ML accuracy claim.
- [ ] **Pending suggestions** shows **"Not enough data yet"** with real count (`< 20` decided cases).
- [ ] Outcome table switches cleanly between **By score band** and **By scoring factor** with sample sizes.
- [ ] **Decision history** shows `"No past decisions yet"`.
- [ ] **Recompute suggestions** and **Rescore open cases** are enabled for `l1manager`.
- [ ] Sign in as `l2manager`, open **Learning** (`/learning`).
- [ ] Sidebar shows `Read only` lock badge on `Learning` and `Settings`.
- [ ] Read-only banner appears and **Recompute suggestions**, **Rescore open cases**, **Approve**, and **Reject** are disabled.

## 2. Demo Outcomes, Recompute, Approve/Reject & Rescore (`1280px`)
- [ ] Run `python backend/seed/demo_outcomes.py` (confirm it creates `26` `DEMO-M9B-*` cases and re-running creates `0` duplicates).
- [ ] Confirm `python backend/seed/demo_outcomes.py` refuses to run when `ENVIRONMENT=production`.
- [ ] Refresh `/learning` as `l1manager`: **Total cases** increases by `26` and **Decided outcomes** shows `24 / 20` (all 7 outcome columns populated).
- [ ] Click **Recompute suggestions** → confirm modal opens → click **Confirm recompute**.
- [ ] Pending table shows factor, current weight, proposed weight (`<= ±20%`), `Pending review` chip (icon + text), evidence rationale with `n=...`, and zero borrower PII.
- [ ] Click **Approve** on `Days past due (DPD)` → submit empty note → inline validation error blocks submit.
- [ ] Enter note and click **Confirm approve** → active model version bumps (`rules-v1` → `rules-v2`), decision appears in **Decision history** with `Approved` chip, and open cases are **not** rescored automatically.
- [ ] Click **Rescore open cases** → confirm modal references `rules-v2` and states paid/closed cases are skipped → confirm → result summary shows rescored count, skipped closed/paid count, and band moves.
- [ ] Verify `PUT /config/settings` rejects `scoring_weight_dpd` and `scoring_model_version` (`422`).
- [ ] Verify `POST /learning/suggestions/{id}/decide` replay returns `409`.

## 3. Manager Score Override & Next Best Actions (`1280px`)
- [ ] Open **Cases** (`/cases`) → click `Ramesh Patil` (`CASE-0001`).
- [ ] Drawer shows **Next best actions** with plain-language reasons and rule-based hint disclaimer (no raw note text).
- [ ] Click **Set score override** → enter short reason (`< 10` chars) → inline error blocks submit.
- [ ] Test as `l2manager`: delta `> 30` points is rejected (`403` / inline validation).
- [ ] Save override with valid reason (`>= 10` chars) and expiry (`1`–`30` days).
- [ ] Drawer displays `Manager override` chip (icon + text), computed score vs effective score, who, why, and expiry.
- [ ] Cases table displays `Manager override` chip + `Computed <score>` and reorders queue by effective score.
- [ ] Click **Revoke override** → confirm → queue returns to computed score ordering; double revoke returns `404`.
- [ ] Verify `PAID` / `CLOSED` cases reject override and revoke (`409`).

## 4. Agent Mobile View (`390px`)
- [ ] Resize to `390x844`, sign in as `agent1`, open `Ramesh Patil` (`CASE-0001`).
- [ ] Worklist and detail have no horizontal overflow (`scrollWidth <= 390`).
- [ ] `Manager override` chip (icon + text) and amber banner display computed score, override score, manager name, reason, and expiry.
- [ ] **Next best actions** renders read-only with reasons and disclaimer.
- [ ] No **Set score override** or **Revoke override** buttons appear for agents.

## 5. Offline Sync Token & Hardening
- [ ] Agent login returns `expires_in: 900` (15 min access token) and `sync_expires_in: 28800` (8 hr sync token); manager login returns `sync_token: null`.
- [ ] `sync_token` is absent from `localStorage` and `sessionStorage`; stored only in memory and AES-GCM encrypted IndexedDB `meta` store.
- [ ] `sync_token` is accepted on `POST /sync/batch` (and self-revocation on `POST /auth/logout`) and returns `401` on `/auth/refresh` and every other route.
- [ ] Logout and idle auto-logout revoke both tokens (falling back to `sync_token` as Bearer if `access_token` returned `401`) and wipe IndexedDB.
- [ ] API responses include `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, and `Cache-Control: no-store` on authenticated JSON.
- [ ] Login rate limit returns `429` with `Retry-After`; `X-Forwarded-For` is ignored unless `TRUST_PROXY_HEADERS=true`.
- [ ] Verify zero console errors and zero unexpected failed network requests (`>= 400`).

## Cleanup
- [ ] Run `python backend/seed/demo_outcomes.py --cleanup` (removes only `DEMO-M9B-*` cases and `PENDING` suggestions).
