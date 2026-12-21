# Decisions Log (Module 11 — Unattended Mode)

This file records design notes and safety-first choices made during Module 11 unattended execution.

## 2026-12-21 — Pre-check: Module P state
- **Finding:** `git status` is clean and `origin/main` is already at `f400826 docs(deploy): add bank onboarding kit, load test report, deployment QA, and screenshots`. All 8 Module P commits are already committed and pushed.
- **Decision:** Skip redoing Module P commits and proceed directly with Module 11, while still executing the complete dual-database pytest suite (SQLite + PostgreSQL) and clean Docker smoke test during Module 11 Section 4.

## 2026-12-21 — Module 11 Design Note
- **Scope:** Demo day pack (`docs/demo/`), safe one-command demo reset & two checkpoint scripts (`scripts/demo_reset.py`, `scripts/demo_reset.ps1`, `scripts/demo_step_ramesh_break_promise.py`, `scripts/demo_step_sneha_nudge.py`), repository polish (`README.md`, `docs/README.md`, `CREDITS.md`, `docs/SKILLS.md`), and final quality pass (dual-DB pytest, Vitest, `i18n:check`, Vite build, Hallmark `sloplint.mjs`, browser QA at `390px`/`1024px`/`1280px` in `en`/`hi`/`mr`, repo hygiene audit, clean Docker smoke test, `docs/FINAL_REPORT.md`).
- **No new features, no new packages, no schema changes, no new API endpoints.** UI changes occur only if browser QA exposes a blocker or major bug (with Hallmark design rules + `sloplint.mjs` after).

## 2026-12-21 — Safety decisions for `scripts/demo_reset.py` and checkpoint scripts
- **Explicit target required:** `demo_reset.py`, `demo_step_ramesh_break_promise.py`, and `demo_step_sneha_nudge.py` require `--target <sqlite-path>` or `--database-url <url>` (never default to `backend/recoveriq.db`).
- **PostgreSQL schema guard:** `--schema` is validated strictly against `^[a-z_][a-z0-9_]{0,62}$` and refuses system schemas including `public`, `pg_catalog`, `information_schema`, and `pg_toast` so a reset can never drop a bank's `public` schema.
- **Atomic rebuild & backup-first on `--force`:** For SQLite, existing non-empty targets are rejected without `--force`; with `--force`, an online SQLite backup is created first (`--backup-dir`, defaulting to alongside the target file), then the fresh DB is built in a temp sibling file and atomically replaced via `os.replace()`. For PostgreSQL, existing populated schemas require `--force` and a successful `pg_dump --schema=<name>` backup before `DROP SCHEMA ... CASCADE`.
- **No secrets printed:** Login table prints usernames, roles, names, and pin codes only, referencing `DEMO_SEED_PASSWORD` without printing any password, token, or encryption key.
- **Non-production guard:** Refuses `ENVIRONMENT=production`/`prod` (or `APP_ENV`) from either process environment or `.env` (read via `dotenv_values`, never printed).

## 2026-12-21 — Checkpoint scripts database targeting
- `scripts/demo_step_ramesh_break_promise.py` and `scripts/demo_step_sneha_nudge.py` also require explicit `--target` or `--database-url` (with optional `--schema`) so presenters cannot accidentally mutate a real database during rehearsal.

## 2026-12-21 — Skills doc location
- `CREDITS.md` lives at repository root and `SKILLS.md` lives at `docs/SKILLS.md` (existing location linked by `README.md` and `CREDITS.md`). Both are updated in place without creating a duplicate root `SKILLS.md`.

## 2026-12-21 — Honest status for submitted deck comparisons
- The submitted hackathon deck file is not stored in the repository (only `reference/skills/` exists inside `reference/`). `docs/demo/TECH_TRUTH_SHEET.md` and `docs/demo/PS_TRACEABILITY.md` therefore compare the deck claims explicitly listed in the task brief (React Native, Node/Express, Google Maps, trained ML model, real gateway/SMS/WhatsApp) and the QUASAR Fintech requirements against the real codebase, noting honestly that the original deck PDF/PPTX is not in the repo to verify any additional slides.
