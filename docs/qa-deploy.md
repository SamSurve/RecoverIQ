# Deployment QA Checklist (Module P)

Run this checklist before handing off or deploying RecoverIQ.

- [ ] `.env` copied from `.env.example` with unique generated secrets (`POSTGRES_PASSWORD`, `SECRET_KEY`, `GATEWAY_WEBHOOK_SECRET`, `FIELD_ENCRYPTION_KEY`, `BLIND_INDEX_KEY`).
- [ ] `.env`, `.env.*`, `*.db`, `node_modules/`, and `reference/` are excluded by `.gitignore` and `.dockerignore`.
- [ ] Docker images inspected: zero `.env`, keys, `*.db`, or `reference/` files inside `app`, `worker`, or `frontend` images.
- [ ] Backend image runs as non-root user (`recoveriq`, UID 10001).
- [ ] Clean `docker compose up --build -d` brings all 5 services (`postgres`, `redis`, `app`, `worker`, `frontend`) to `healthy`.
- [ ] `alembic upgrade head` completes cleanly on PostgreSQL and matches all 20 tables + `branch`, `region`, `portfolio_code` columns.
- [ ] `SEED_DEMO_DATA=true` with `ENVIRONMENT=production` exits non-zero and refuses to seed.
- [ ] `GET /api/health` returns `200 {"status":"ok"}` and `GET /api/ready` returns `200 {"status":"ready","database":"ok","redis":"ok"}`.
- [ ] `frontend` serves SPA routes (`/login`, `/cases`, `/overview`, `/pay/demo`) with `200` and security headers (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`).
- [ ] `scripts/smoke_test.py` passes against the running stack without printing secrets.
- [ ] Full backend `pytest` passes on BOTH SQLite and PostgreSQL (including audit concurrency test).
- [ ] Frontend `vitest`, `i18n:check`, `build`, and Hallmark `sloplint` pass.
- [ ] Browser QA verified at `390px` (agent mobile) and `1280px` (manager laptop) with screenshots saved under `docs/qa-screenshots/`.
- [ ] Load test executed against Docker stack and recorded honestly in `docs/load-test.md`.
- [ ] Backup and restore helper verified on a disposable DB copy.
